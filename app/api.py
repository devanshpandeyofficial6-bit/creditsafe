import hashlib, os, secrets, time, uuid
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest, multiprocess
from app.common import db, enqueue, log, redis

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
MAX_ACTIVE_JOBS_PER_USER = 3
USER_GENERATE_RATE_LIMIT = int(os.environ.get("USER_GENERATE_RATE_LIMIT", "10"))
USER_GENERATE_RATE_WINDOW_S = 10
SESSION_TTL_SECONDS = 3600
MAX_LOGIN_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 300
ENABLE_DEMO_TOKENS = os.environ.get("ENABLE_DEMO_TOKENS", "true").lower() in ("1", "true", "yes")
_PH = PasswordHasher()
_DUMMY_HASH = _PH.hash("dummy-timing-equalizer-not-a-real-password")
REQS = Counter("http_requests_total", "requests", ["status"])
LAT = Histogram("http_request_seconds", "latency")
ADMIN_ACCESS = Counter("admin_access_total", "admin endpoint access attempts", ["outcome"])
AUTH_EVENTS = Counter("auth_events_total", "login and session events", ["outcome"])

@app.middleware("http")
async def observe(request: Request, call_next):
    rid, start = str(uuid.uuid4()), time.time()
    request.state.request_id = rid
    try:
        res = await call_next(request)
    except Exception as e:
        REQS.labels("500").inc()
        log("error", request_id=rid, error=type(e).__name__)
        raise
    REQS.labels(str(res.status_code)).inc()
    LAT.observe(time.time() - start)
    res.headers["X-Request-ID"] = rid
    log("request", request_id=rid, path=request.url.path, status=res.status_code)
    return res

def user_with_role(cur, auth):
    token = auth.removeprefix("Bearer ")
    if not token:
        raise HTTPException(401, "unauthorized")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    row = None
    if ENABLE_DEMO_TOKENS:
        cur.execute("SELECT id, role FROM lookup_user(%s)", (token_hash,))
        row = cur.fetchone()
    if not row or row[0] is None:
        cur.execute("SELECT user_id, role FROM lookup_auth_session(%s)", (token_hash,))
        row = cur.fetchone()
    if not row or row[0] is None:
        raise HTTPException(401, "unauthorized")
    cur.execute("SELECT set_config('app.uid', %s, true)", (str(row[0]),))
    return row[0], row[1]

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)

@app.post("/api/auth/login")
def login(request: Request, body: LoginRequest):
    rid = getattr(request.state, "request_id", None)
    fail_status = None
    fail_detail = None
    with db() as c, c.cursor() as cur:
        cur.execute(
            "SELECT user_id, role, password_hash, failed_attempts, locked_until FROM get_login_record(%s)",
            (body.username,),
        )
        row = cur.fetchone()
        if not row:
            try:
                _PH.verify(_DUMMY_HASH, body.password)
            except (VerifyMismatchError, InvalidHashError):
                pass
            AUTH_EVENTS.labels("invalid_user").inc()
            log("login_failed", request_id=rid, reason="unknown_user")
            fail_status, fail_detail = 401, "invalid credentials"
        else:
            uid, role, password_hash, _failed_attempts, locked_until = row
            is_locked = False
            if locked_until is not None:
                cur.execute("SELECT %s::timestamptz > now()", (locked_until,))
                is_locked = bool(cur.fetchone()[0])
            if is_locked:
                try:
                    _PH.verify(_DUMMY_HASH, body.password)
                except (VerifyMismatchError, InvalidHashError):
                    pass
                AUTH_EVENTS.labels("locked").inc()
                log("login_locked", request_id=rid, user_id=uid)
                fail_status, fail_detail = 401, "invalid credentials"
            else:
                try:
                    _PH.verify(password_hash, body.password)
                except (VerifyMismatchError, InvalidHashError):
                    cur.execute(
                        "SELECT failed_attempts, locked_until FROM record_login_failure(%s, %s, %s)",
                        (body.username, MAX_LOGIN_FAILURES, LOGIN_LOCKOUT_SECONDS),
                    )
                    new_fails, new_locked = cur.fetchone()
                    if new_locked is not None:
                        AUTH_EVENTS.labels("lockout_triggered").inc()
                        log("account_locked", request_id=rid, user_id=uid, failed_attempts=new_fails)
                        fail_status, fail_detail = 401, "invalid credentials"
                    else:
                        AUTH_EVENTS.labels("bad_password").inc()
                        log("login_failed", request_id=rid, user_id=uid, failed_attempts=new_fails)
                        fail_status, fail_detail = 401, "invalid credentials"
                else:
                    cur.execute("SELECT record_login_success(%s)", (body.username,))
                    session_token = secrets.token_urlsafe(32)
                    token_hash = hashlib.sha256(session_token.encode()).hexdigest()
                    cur.execute(
                        "SELECT create_auth_session(%s, %s, %s)",
                        (uid, token_hash, SESSION_TTL_SECONDS),
                    )
                    expires_at = cur.fetchone()[0]
    if fail_status is not None:
        raise HTTPException(fail_status, fail_detail)
    AUTH_EVENTS.labels("login_ok").inc()
    log("login_ok", request_id=rid, user_id=uid, role=role)
    return {"session_token": session_token, "expires_at": expires_at.isoformat(), "role": role}

@app.post("/api/auth/logout")
def logout(request: Request, authorization: str = Header("")):
    rid = getattr(request.state, "request_id", None)
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "unauthorized")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db() as c, c.cursor() as cur:
        cur.execute("SELECT revoke_auth_session(%s)", (token_hash,))
        revoked = cur.fetchone()[0]
    if not revoked:
        raise HTTPException(401, "unauthorized")
    AUTH_EVENTS.labels("logout").inc()
    log("logout_ok", request_id=rid)
    return {"logged_out": True}

def user(cur, auth):
    uid, _role = user_with_role(cur, auth)
    return uid

class Generate(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)

def _check_user_generate_rate(uid: int, rid: str | None) -> None:
    window = int(time.time() // USER_GENERATE_RATE_WINDOW_S)
    key = f"rl:gen:{uid}:{window}"
    try:
        count = redis.incr(key)
        if count == 1:
            redis.expire(key, USER_GENERATE_RATE_WINDOW_S * 2)
    except Exception:
        log("rate_limit_check_failed", request_id=rid, user_id=uid)
        return
    if count > USER_GENERATE_RATE_LIMIT:
        log("user_rate_limited", request_id=rid, user_id=uid, count=count)
        raise HTTPException(429, "rate limit exceeded")

@app.post("/api/generate", status_code=202)
def generate(request: Request, body: Generate, authorization: str = Header(""), idempotency_key: str = Header(min_length=8, max_length=80)):
    rid = getattr(request.state, "request_id", None)
    with db() as c, c.cursor() as cur:
        uid = user(cur, authorization)
        _check_user_generate_rate(uid, rid)
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (uid,))  # one spend at a time per user
        cur.execute("SELECT id, prompt FROM jobs WHERE idem_key=%s", (idempotency_key,))
        old = cur.fetchone()
        if old:
            if old[1] != body.prompt:
                log("idempotency_conflict", request_id=rid, user_id=uid, job_id=str(old[0]))
                raise HTTPException(409, "idempotency key already used with a different prompt")
            return {"job_id": str(old[0]), "replayed": True}
        cur.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')")
        if cur.fetchone()[0] >= MAX_ACTIVE_JOBS_PER_USER:
            log("user_cap_exceeded", request_id=rid, user_id=uid)
            raise HTTPException(429, "too many active jobs (max 3)")
        cur.execute("SELECT coalesce(sum(amount),0) FROM ledger")
        if cur.fetchone()[0] < 1:
            raise HTTPException(402, "no credits")
        cur.execute("INSERT INTO jobs(user_id,idem_key,prompt) VALUES (%s,%s,%s) RETURNING id", (uid, idempotency_key, body.prompt))
        job_id = cur.fetchone()[0]
        cur.execute("INSERT INTO ledger(user_id,job_id,kind,amount) VALUES (%s,%s,'reserve',-1)", (uid, job_id))
    try:
        enqueue(job_id)
    except Exception:
        log("enqueue_failed", request_id=rid, job_id=str(job_id))  # sweeper re-queues it
    log("job_created", request_id=rid, job_id=str(job_id))
    return {"job_id": str(job_id), "replayed": False}

@app.get("/api/jobs/{job_id}")
def job(job_id: uuid.UUID, authorization: str = Header("")):
    with db() as c, c.cursor() as cur:
        user(cur, authorization)
        cur.execute("SELECT status, attempts FROM jobs WHERE id=%s", (job_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(404, "not found")
    return {"status": row[0], "attempts": row[1]}

@app.get("/api/credits")
def credits(authorization: str = Header("")):
    with db() as c, c.cursor() as cur:
        user(cur, authorization)
        cur.execute("SELECT coalesce(sum(amount),0) FROM ledger")
        return {"balance": cur.fetchone()[0]}

@app.get("/api/ledger")
def ledger(authorization: str = Header("")):
    with db() as c, c.cursor() as cur:
        user(cur, authorization)
        cur.execute(
            "SELECT id, job_id::text, kind, amount FROM ledger ORDER BY id DESC LIMIT 100"
        )
        rows = [
            {"id": r[0], "job_id": r[1], "kind": r[2], "amount": r[3]}
            for r in cur.fetchall()
        ]
        return {"rows": rows}

@app.get("/api/admin/summary")
def admin_summary(request: Request, authorization: str = Header("")):
    rid = getattr(request.state, "request_id", None)
    with db() as c, c.cursor() as cur:
        uid, role = user_with_role(cur, authorization)
        if role != "admin":
            ADMIN_ACCESS.labels("denied").inc()
            log("admin_access_denied", request_id=rid, user_id=uid, role=role)
            raise HTTPException(403, "forbidden")
        ADMIN_ACCESS.labels("allowed").inc()
        log("admin_access_allowed", request_id=rid, user_id=uid, role=role)
        return {"role": role, "user_id": uid, "mode": "read-only"}

@app.get("/metrics")
def metrics():
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
    return Response(generate_latest(), media_type="text/plain")
