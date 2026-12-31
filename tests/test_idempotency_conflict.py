#!/usr/bin/env python3
"""Test Item 1: same idempotency key + same prompt replays (202); different prompt returns 409 with no charge."""
from __future__ import annotations

import hashlib
import json
import secrets
import subprocess
import sys
import urllib.error
import urllib.request

BASE_URL = "http://127.0.0.1:18080"


def psql_owner(sql: str) -> str:
    res = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-q", "-U", "owner", "-d", "creditsafe", "-tAc", sql],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip())
    return res.stdout.strip()


def req(method: str, path: str, token: str, payload: dict | None = None, idem_key: str | None = None) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    data = None
    if idem_key:
        headers["Idempotency-Key"] = idem_key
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
    token = f"idemtest_{secrets.token_urlsafe(16)}"
    tok_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    key = f"idem-conflict-{secrets.token_hex(6)}"
    uid = None
    try:
        uid = int(psql_owner(f"INSERT INTO users(token_hash, role) VALUES ('{tok_hash}', 'user') RETURNING id;").splitlines()[0])
        psql_owner(f"INSERT INTO ledger(user_id, job_id, kind, amount) VALUES ({uid}, NULL, 'grant', 5);")

        # 1. Initial request -> 202, replayed=False, balance 5 -> 4
        c1, d1 = req("POST", "/api/generate", token, {"prompt": "original prompt"}, key)
        assert c1 == 202 and d1.get("replayed") is False, f"unexpected first response: {c1} {d1}"
        job_id = d1["job_id"]
        _, b1 = req("GET", "/api/credits", token)
        assert b1["balance"] == 4, f"expected balance 4, got {b1}"
        print(f"PASS: initial request 202 replayed=False job_id={job_id} balance=4")

        # 2. Same key + same prompt -> 202, replayed=True, same job_id, balance still 4
        c2, d2 = req("POST", "/api/generate", token, {"prompt": "original prompt"}, key)
        assert c2 == 202 and d2.get("replayed") is True and d2.get("job_id") == job_id, (
            f"unexpected replay response: {c2} {d2}"
        )
        _, b2 = req("GET", "/api/credits", token)
        assert b2["balance"] == 4, f"expected balance 4 after replay, got {b2}"
        print("PASS: same key + same prompt returns 202 replayed=True same job_id balance=4")

        # 3. Same key + different prompt -> 409, balance still 4
        c3, d3 = req("POST", "/api/generate", token, {"prompt": "different prompt"}, key)
        assert c3 == 409, f"expected 409 for mismatched prompt, got {c3} {d3}"
        _, b3 = req("GET", "/api/credits", token)
        assert b3["balance"] == 4, f"expected balance 4 after 409, got {b3}"
        print(f"PASS: same key + different prompt returns 409 ({d3.get('detail')}) balance=4")
        return 0
    finally:
        if uid is not None:
            psql_owner(f"DELETE FROM ledger WHERE user_id = {uid}; DELETE FROM jobs WHERE user_id = {uid}; DELETE FROM users WHERE id = {uid};")
            print(f"CLEANUP: removed temp user id={uid}")


if __name__ == "__main__":
    sys.exit(main())
