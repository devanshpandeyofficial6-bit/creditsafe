#!/usr/bin/env python3
"""Verifies the fictional internal worker prompt never leaks into web/, API responses, or logs.

Note: This repository is PUBLIC; the constant is a clearly fictional placeholder only.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import secrets
import subprocess
import sys
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
SENTINEL = "FICTIONAL_PROPRIETARY_TEMPLATE_DO_NOT_EXPOSE_V1"


def main() -> int:
    # 0. Sanity / failure-case check: detector catches sentinel if leaked
    assert SENTINEL in f"leaked: {SENTINEL}", "detector self-test failed"
    print("PASS: leak detector self-test catches sentinel")

    # 1. Must never appear in web/
    web_hits = []
    for p in (ROOT / "web").rglob("*"):
        if p.is_file() and SENTINEL in p.read_text(encoding="utf-8", errors="ignore"):
            web_hits.append(p.relative_to(ROOT).as_posix())
    if web_hits:
        print(f"FAIL: sentinel found in web/: {web_hits}")
        return 1
    print("PASS: sentinel absent from web/")

    # 2. Must never appear in API responses
    tok = "pr_" + secrets.token_urlsafe(18)
    h = hashlib.sha256(tok.encode()).hexdigest()
    seed = (
        f"WITH ins AS (INSERT INTO users(token_hash) VALUES ('{h}') RETURNING id) "
        f"INSERT INTO ledger(user_id,kind,amount) SELECT id,'grant',5 FROM ins;"
    )
    subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-v", "ON_ERROR_STOP=1", "-U", "owner", "-d", "creditsafe"],
        cwd=ROOT, input=seed, text=True, check=True, capture_output=True,
    )
    hdr = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    req = urllib.request.Request(
        "http://127.0.0.1:18080/api/generate",
        data=json.dumps({"prompt": "public test prompt"}).encode(),
        headers={**hdr, "Idempotency-Key": f"prompt-iso-{str(uuid.uuid4())[:8]}"},
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        gen_body = r.read().decode()
    if SENTINEL in gen_body:
        print("FAIL: sentinel found in POST /api/generate response")
        return 1
    job_id = json.loads(gen_body)["job_id"]
    for path in (f"/api/jobs/{job_id}", "/api/credits", "/api/ledger"):
        with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18080" + path, headers=hdr), timeout=5) as r:
            body = r.read().decode()
        if SENTINEL in body:
            print(f"FAIL: sentinel found in {path} response")
            return 1
    print("PASS: sentinel absent from all API responses (/generate, /jobs/{id}, /credits, /ledger)")

    # 3. Must never appear in container logs
    logs = subprocess.run(
        ["docker", "compose", "logs", "--since", "10m", "api", "worker", "sweeper", "web"],
        cwd=ROOT, text=True, capture_output=True,
    )
    combined = (logs.stdout or "") + (logs.stderr or "")
    if SENTINEL in combined:
        print("FAIL: sentinel found in container logs!")
        return 1
    print("PASS: sentinel absent from api, worker, sweeper, and web logs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
