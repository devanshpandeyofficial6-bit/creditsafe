#!/usr/bin/env python3
"""Verifies PostgreSQL RLS and GRANT protections for the `api` role.

Runs inside a rolled-back transaction via `docker compose exec -T db psql -U owner -d creditsafe`
so it requires no credentials, never reads .env, and leaves no test rows behind.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

SQL_SETUP = """
BEGIN;
DO $$
DECLARE
  uid_a int;
  uid_b int;
  job_b uuid;
  cnt int;
BEGIN
  INSERT INTO users(token_hash) VALUES ('dbtest_hash_user_a') RETURNING id INTO uid_a;
  INSERT INTO users(token_hash) VALUES ('dbtest_hash_user_b') RETURNING id INTO uid_b;
  INSERT INTO jobs(user_id, idem_key, prompt) VALUES (uid_b, 'dbtest-job-b-key', 'secret prompt b') RETURNING id INTO job_b;
  INSERT INTO ledger(user_id, job_id, kind, amount) VALUES (uid_b, job_b, 'reserve', -1);

  PERFORM set_config('app.uid', uid_a::text, true);
  SET LOCAL ROLE api;

  -- 1. Cannot read another user's jobs row
  SELECT count(*) INTO cnt FROM jobs WHERE id = job_b;
  IF cnt <> 0 THEN
    RAISE EXCEPTION 'FAIL: api role read user B job row (count=%)', cnt;
  END IF;
  RAISE NOTICE 'PASS: api role cannot read another user''s jobs row (count=0)';

  -- 2. Cannot read another user's ledger row
  SELECT count(*) INTO cnt FROM ledger WHERE user_id = uid_b;
  IF cnt <> 0 THEN
    RAISE EXCEPTION 'FAIL: api role read user B ledger row (count=%)', cnt;
  END IF;
  RAISE NOTICE 'PASS: api role cannot read another user''s ledger row (count=0)';

  -- 3. Cannot grant credits (RLS policy reserve_only blocks kind='grant')
  BEGIN
    INSERT INTO ledger(user_id, kind, amount) VALUES (uid_a, 'grant', 999);
    RAISE EXCEPTION 'FAIL: api role was allowed to grant credits!';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: api role blocked from granting credits (RLS insufficient_privilege)';
  END;

  -- 4. Cannot UPDATE ledger
  BEGIN
    UPDATE ledger SET amount = 999 WHERE user_id = uid_a;
    RAISE EXCEPTION 'FAIL: api role was allowed to UPDATE ledger!';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: api role blocked from UPDATE ledger (insufficient_privilege)';
  END;

  -- 5. Cannot DELETE FROM ledger
  BEGIN
    DELETE FROM ledger WHERE user_id = uid_a;
    RAISE EXCEPTION 'FAIL: api role was allowed to DELETE FROM ledger!';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: api role blocked from DELETE FROM ledger (insufficient_privilege)';
  END;
END $$;
ROLLBACK;
"""


def main() -> int:
    proc = subprocess.run(
        [
            "docker", "compose", "exec", "-T", "db",
            "psql", "-v", "ON_ERROR_STOP=1", "-U", "owner", "-d", "creditsafe",
        ],
        cwd=ROOT,
        input=SQL_SETUP,
        text=True,
        capture_output=True,
    )
    if proc.stdout:
        print(proc.stdout.strip())
    if proc.stderr:
        print(proc.stderr.strip())
    if proc.returncode != 0:
        print(f"FAIL: psql exited with {proc.returncode}")
        return proc.returncode
    print("ALL 5 DB SECURITY CHECKS PASSED (transaction rolled back cleanly)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
