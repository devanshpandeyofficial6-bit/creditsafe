import random, time
from app.common import db, enqueue, log

MAX_ATTEMPTS = 3

# NOTE: This repository is PUBLIC. Never place real proprietary prompts in source control.
# In production, load internal prompt templates from a private secrets manager / backend config.
_INTERNAL_SYSTEM_PROMPT = "FICTIONAL_PROPRIETARY_TEMPLATE_DO_NOT_EXPOSE_V1"

def _compose_internal_prompt(user_prompt: str) -> str:
    """Used strictly inside the worker process; never logged, returned, or persisted."""
    return f"{_INTERNAL_SYSTEM_PROMPT}\n---\n{user_prompt}"

def finish(cur, job_id, status):
    """Settle or release exactly once: only a non-final job can change."""
    cur.execute("UPDATE jobs SET status=%s, updated_at=now() WHERE id=%s AND status IN ('queued','running') RETURNING user_id", (status, job_id))
    row = cur.fetchone()
    if row:
        kind, amount = ("settle", 0) if status == "succeeded" else ("release", 1)
        cur.execute("INSERT INTO ledger(user_id,job_id,kind,amount) VALUES (%s,%s,%s,%s)", (row[0], job_id, kind, amount))
        log("job_" + status, job_id=job_id)

def run(job_id):
    with db() as c, c.cursor() as cur:
        cur.execute("UPDATE jobs SET status='running', attempts=attempts+1, updated_at=now() WHERE id=%s AND status='queued' RETURNING attempts, prompt", (job_id,))
        row = cur.fetchone()
    if not row:
        return
    attempts, prompt = row
    _rendered_prompt = _compose_internal_prompt(prompt)  # internal worker use only
    log("job_started", job_id=job_id, attempt=attempts)
    time.sleep(random.randint(30, 90))
    failed = prompt.startswith("fail")  # test hook for simulated failure
    retry = failed and attempts < MAX_ATTEMPTS
    with db() as c, c.cursor() as cur:
        if retry:
            cur.execute("UPDATE jobs SET status='queued', updated_at=now() WHERE id=%s AND status='running'", (job_id,))
        else:
            finish(cur, job_id, "failed" if failed else "succeeded")
    if retry:
        log("job_retry", job_id=job_id)
        enqueue(job_id)
