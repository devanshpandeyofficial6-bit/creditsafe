import json, os, threading, time
from psycopg_pool import ConnectionPool
from redis import Redis
from rq import Queue

redis = Redis.from_url("redis://redis:6379")
queue = Queue("jobs", connection=redis)

_pool_lock = threading.Lock()
_pool: ConnectionPool | None = None

def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = ConnectionPool(
                    os.environ["DATABASE_URL"],
                    min_size=1,
                    max_size=20,
                    open=True,
                )
    return _pool

def db():
    return _get_pool().connection()

def log(event, **fields):
    print(json.dumps({"ts": time.time(), "event": event, **fields}), flush=True)

def enqueue(job_id):
    queue.enqueue("app.worker.run", str(job_id), job_id=str(job_id), job_timeout=180)