#!/usr/bin/env python3
"""Test-only script: seeds 50 synthetic load-test users into PostgreSQL without modifying db/init.sh.

Generated bearer tokens are written to .loadtest_tokens.json (gitignored) and NEVER printed.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import secrets
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOKENS_FILE = ROOT / ".loadtest_tokens.json"
COUNT = 50
GRANT_AMOUNT = 10


def main() -> int:
    tokens: list[str] = [f"lt_{secrets.token_urlsafe(24)}" for _ in range(COUNT)]
    sql_lines = ["BEGIN;"]
    for tok in tokens:
        h = hashlib.sha256(tok.encode("utf-8")).hexdigest()
        sql_lines.append(
            f"WITH ins AS ("
            f"INSERT INTO users(token_hash) VALUES ('{h}') "
            f"ON CONFLICT (token_hash) DO NOTHING RETURNING id"
            f") INSERT INTO ledger(user_id, kind, amount) SELECT id, 'grant', {GRANT_AMOUNT} FROM ins;"
        )
    sql_lines.append("COMMIT;")
    sql = "\n".join(sql_lines) + "\n"

    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-v", "ON_ERROR_STOP=1", "-U", "owner", "-d", "creditsafe"],
        cwd=ROOT,
        input=sql,
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        print("FAIL: could not seed synthetic users")
        print(proc.stderr)
        return 1

    # Place copy inside loadtest/.loadtest_tokens.json? No, mount at root-relative path or write to loadtest/ (gitignored)
    TOKENS_FILE.write_text(json.dumps(tokens), encoding="utf-8")
    print(f"OK: seeded {COUNT} synthetic users ({GRANT_AMOUNT} credits each); tokens saved to gitignored {TOKENS_FILE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
