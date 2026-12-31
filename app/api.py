import hashlib, time, uuid
from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from prometheus_client import Counter, Histogram, generate_latest
from app.common import db, enqueue, log

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
MAX_ACTIVE_JOBS_PER_USER = 3
REQS = Counter("http_requests_total", "requests", ["status"])
LAT = Histogram("http_request_seconds", "latency")
ADMIN_ACCESS = Counter("admin_access_total", "admin endpoint access attempts", ["outcome"])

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
    cur.execute("SELECT id, role FROM lookup_user(%s)", (hashlib.sha256(token.encode()).hexdigest(),))
    row = cur.fetchone()
    if not row or row[0] is None:
        raise HTTPException(401, "unauthorized")
    cur.execute("SELECT set_config('app.uid', %s, true)", (str(row[0]),))
    return row[0], row[1]

def user(cur, auth):
    uid, _role = user_with_role(cur, auth)
    return uid

class Generate(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)

@app.post("/api/generate", status_code=202)
def generate(request: Request, body: Generate, authorization: str = Header(""), idempotency_key: str = Header(min_length=8, max_length=80)):
    rid = getattr(request.state, "request_id", None)
    with db() as c, c.cursor() as cur:
        uid = user(cur, authorization)
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (uid,))  # one spend at a time per user
        cur.execute("SELECT id FROM jobs WHERE idem_key=%s", (idempotency_key,))
        old = cur.fetchone()
        if old:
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
    return Response(generate_latest(), media_type="text/plain")
