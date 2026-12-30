import json, os, time
import psycopg
from redis import Redis
from rq import Queue

redis = Redis.from_url("redis://redis:6379")
queue = Queue("jobs", connection=redis)

def db():
    return psycopg.connect(os.environ["DATABASE_URL"])

def log(event, **fields):
    print(json.dumps({"ts": time.time(), "event": event, **fields}), flush=True)

def enqueue(job_id):
    queue.enqueue("app.worker.run", str(job_id), job_id=str(job_id), job_timeout=180)
