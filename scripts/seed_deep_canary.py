#!/usr/bin/env python3
"""Seed a dedicated test user for the deep canary without editing db/init.sh or .env.

Writes the generated token hash into Postgres via `docker compose exec -T db psql`
and prints instructions to add DEEP_CANARY_TOKEN to .env. Never prints existing secrets.
"""
from __future__ import annotations

import hashlib
import pathlib
import secrets
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOKEN_FILE = ROOT / ".deep_canary_token"
INITIAL_CREDITS = 500


def main() -> int:
    token = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    sql = (
        f"INSERT INTO users(token_hash, role) VALUES ('{token_hash}', 'user') "
        f"ON CONFLICT (token_hash) DO NOTHING RETURNING id;"
    )
    res = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-q", "-U", "owner", "-d", "creditsafe", "-tAc", sql],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"FAIL: could not insert deep canary user: {res.stderr.strip()}", file=sys.stderr)
        return 1
    uid = res.stdout.strip().splitlines()[0].strip() if res.stdout.strip() else ""
    if not uid.isdigit():
        print(f"FAIL: unexpected user id output: {res.stdout.strip()!r}", file=sys.stderr)
        return 1

    grant_sql = f"INSERT INTO ledger(user_id, job_id, kind, amount) VALUES ({uid}, NULL, 'grant', {INITIAL_CREDITS});"
    gres = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-U", "owner", "-d", "creditsafe", "-tAc", grant_sql],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if gres.returncode != 0:
        print(f"FAIL: could not grant credits: {gres.stderr.strip()}", file=sys.stderr)
        return 1

    TOKEN_FILE.write_text(token, encoding="utf-8")
    print(f"PASS: seeded deep canary user id={uid} with {INITIAL_CREDITS} credits.")
    print(f"Token written locally to gitignored file {TOKEN_FILE.name} (not printed).")
    print("Add DEEP_CANARY_TOKEN=<value-from-.deep_canary_token> to your .env to enable the scheduled deep-canary service.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
