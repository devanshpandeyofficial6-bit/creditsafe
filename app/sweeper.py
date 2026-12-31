"""Reconciles abandoned jobs and exports business metrics."""
from datetime import datetime, timezone
import time
from prometheus_client import Counter, Gauge, start_http_server
from rq import Worker
from app.common import db, enqueue, log, queue, redis
from app.worker import finish, MAX_ATTEMPTS

HEARTBEAT_MAX_AGE_SECONDS = 90

QLEN = Gauge("queue_length", "waiting jobs")
WORKERS = Gauge("workers_alive", "registered workers with recent heartbeat")
JOBS = Gauge("jobs", "jobs by status", ["status"])
BAD = Gauge("credits_unreconciled", "failed without refund, or unfinished over 10 min")
SWEEP_ERRORS = Counter("sweeper_errors_total", "total failed sweeper cycles")
SWEEP_LAST_OK = Gauge("sweeper_last_success_timestamp_seconds", "unix timestamp of last successful sweep")

def count_alive_workers() -> int:
    """Count only RQ workers whose Redis hash exists and whose heartbeat is recent."""
    now = datetime.now(timezone.utc)
    alive = 0
    for w in Worker.all(connection=redis):
        hb = w.last_heartbeat
        if hb is None:
            continue
        if hb.tzinfo is None:
            hb = hb.replace(tzinfo=timezone.utc)
        if (now - hb).total_seconds() <= HEARTBEAT_MAX_AGE_SECONDS:
            alive += 1
    return alive

def sweep():
    with db() as c, c.cursor() as cur:
        cur.execute("SELECT id::text, status, attempts FROM jobs WHERE (status='running' AND updated_at < now()-interval '150 seconds') OR (status='queued' AND updated_at < now()-interval '60 seconds')")
        for job_id, status, attempts in cur.fetchall():
            waiting = queue.fetch_job(job_id)
            if status == "queued" and waiting and waiting.get_status() == "queued":
                continue
            if attempts >= MAX_ATTEMPTS:
                finish(cur, job_id, "failed")
                continue
            cur.execute("UPDATE jobs SET status='queued', updated_at=now() WHERE id=%s AND status=%s", (job_id, status))
            if cur.rowcount:
                c.commit()
                enqueue(job_id)
                log("job_recovered", job_id=job_id)
        cur.execute("SELECT status, count(*) FROM jobs GROUP BY status")
        counts = dict(cur.fetchall())
        for s in ("queued", "running", "succeeded", "failed"):
            JOBS.labels(s).set(counts.get(s, 0))
        cur.execute("""SELECT count(*) FROM jobs j WHERE (status='failed' AND NOT EXISTS
          (SELECT 1 FROM ledger l WHERE l.job_id=j.id AND kind='release'))
          OR (status IN ('queued','running') AND created_at < now()-interval '10 minutes')""")
        BAD.set(cur.fetchone()[0])
    QLEN.set(len(queue))
    WORKERS.set(count_alive_workers())

if __name__ == "__main__":
    start_http_server(9100)
    while True:
        try:
            sweep()
            SWEEP_LAST_OK.set(time.time())
        except Exception as e:
            SWEEP_ERRORS.inc()
            log("sweep_error", error=type(e).__name__)
        time.sleep(15)
