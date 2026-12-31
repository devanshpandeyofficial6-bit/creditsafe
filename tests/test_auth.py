#!/usr/bin/env python3
"""Integration test for Item 2: argon2 login, expiring sessions, logout, lockout, and DB privilege boundary."""
from __future__ import annotations

import hashlib
import json
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

try:
    from argon2 import PasswordHasher

    def hash_password(pw: str) -> str:
        return PasswordHasher().hash(pw)
except ImportError:
    def hash_password(pw: str) -> str:
        res = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "api", "python", "-c",
                "import sys; from argon2 import PasswordHasher; print(PasswordHasher().hash(sys.argv[1]))",
                pw,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

BASE_URL = "http://127.0.0.1:18080"


def psql_owner(sql: str) -> str:
    res = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-q", "-U", "owner", "-d", "creditsafe", "-tAc", sql],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"psql failed: {res.stderr.strip()}")
    return res.stdout.strip()


def req(method: str, path: str, payload: dict | None = None, token: str | None = None) -> tuple[int, dict]:
    headers = {}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    r = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"raw": body[:200]}
        return exc.code, parsed


def main() -> int:
    username = f"auth_test_{secrets.token_hex(4)}"
    password = f"TestPass!{secrets.token_hex(6)}"
    pw_hash = hash_password(password)
    tok_hash = hashlib.sha256(secrets.token_bytes(24)).hexdigest()
    uid = None
    try:
        out = psql_owner(f"INSERT INTO users(token_hash, role) VALUES ('{tok_hash}', 'user') RETURNING id;")
        uid = int(out.splitlines()[0].strip())
        psql_owner(
            f"INSERT INTO auth_credentials(user_id, username, password_hash) "
            f"VALUES ({uid}, '{username}', '{pw_hash}');"
        )
        print(f"SETUP: created temp user id={uid} username={username} hash_prefix={pw_hash[:10]}")

        # 1. Wrong password -> 401
        code, _ = req("POST", "/api/auth/login", {"username": username, "password": "wrong"})
        assert code == 401, f"expected 401 for wrong password, got {code}"
        print("PASS: wrong password returns 401")

        # 2. Correct password -> 200 session_token
        code, data = req("POST", "/api/auth/login", {"username": username, "password": password})
        assert code == 200 and data.get("session_token"), f"expected 200 session, got {code} {data}"
        sess = data["session_token"]
        print(f"PASS: correct password returns 200 with expiring session (role={data.get('role')})")

        # 3. Session works on /api/credits, denied on /api/admin/summary (403)
        code, _ = req("GET", "/api/credits", token=sess)
        assert code == 200, f"expected 200 /api/credits with session, got {code}"
        code, _ = req("GET", "/api/admin/summary", token=sess)
        assert code == 403, f"expected 403 /api/admin/summary for user role, got {code}"
        print("PASS: session accesses /api/credits (200) and gets 403 on /api/admin/summary")

        # 4. Logout revokes session -> subsequent request returns 401
        code, ldata = req("POST", "/api/auth/logout", token=sess)
        assert code == 200 and ldata.get("logged_out") is True, f"expected logout 200, got {code} {ldata}"
        code, _ = req("GET", "/api/credits", token=sess)
        assert code == 401, f"expected 401 after logout, got {code}"
        print("PASS: logout revokes session (401 after logout)")

        # 5. Expired session -> 401
        code, data2 = req("POST", "/api/auth/login", {"username": username, "password": password})
        assert code == 200
        sess2 = data2["session_token"]
        s2_hash = hashlib.sha256(sess2.encode("utf-8")).hexdigest()
        psql_owner(f"UPDATE auth_sessions SET expires_at = now() - interval '1 minute' WHERE token_hash = '{s2_hash}';")
        code, _ = req("GET", "/api/credits", token=sess2)
        assert code == 401, f"expected 401 for expired session, got {code}"
        print("PASS: expired session returns 401")

        # 6. Lockout after 5 repeated failures -> uniform 401 "invalid credentials" even with correct password
        # Pace requests slightly so we test API lockout rather than Nginx's 1r/s burst=5 login_limit.
        codes = []
        details = []
        for _ in range(5):
            time.sleep(1.1)
            c, d = req("POST", "/api/auth/login", {"username": username, "password": "wrong"})
            codes.append(c)
            details.append(d.get("detail"))
        assert codes == [401, 401, 401, 401, 401], f"unexpected failure sequence: {codes}"
        assert all(x == "invalid credentials" for x in details), f"non-uniform failure details: {details}"
        time.sleep(1.1)
        code, locked_data = req("POST", "/api/auth/login", {"username": username, "password": password})
        assert code == 401 and locked_data.get("detail") == "invalid credentials", (
            f"expected uniform 401 invalid credentials while locked out, got {code} {locked_data}"
        )
        print(f"PASS: lockout returns uniform 401 'invalid credentials' ({codes}) and blocks correct password (401)")

        # 7. api role cannot directly SELECT auth_credentials or auth_sessions
        for tbl in ("auth_credentials", "auth_sessions"):
            chk = subprocess.run(
                ["docker", "compose", "exec", "-T", "db", "psql", "-U", "api", "-d", "creditsafe", "-c", f"SELECT count(*) FROM {tbl};"],
                capture_output=True,
                text=True,
            )
            assert chk.returncode != 0 and "permission denied" in chk.stderr.lower(), (
                f"expected permission denied for api on {tbl}, got rc={chk.returncode} err={chk.stderr}"
            )
        print("PASS: api role denied direct SELECT on auth_credentials and auth_sessions")
        return 0
    finally:
        if uid is not None:
            psql_owner(f"DELETE FROM users WHERE id = {uid};")
            print(f"CLEANUP: removed temp user id={uid}")


if __name__ == "__main__":
    sys.exit(main())
