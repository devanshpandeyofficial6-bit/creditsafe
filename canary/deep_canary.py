"""Deep canary: submits a real job with a new Idempotency-Key and polls until succeeded."""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from prometheus_client import Counter, Gauge, start_http_server

BASE_URL = os.environ.get("DEEP_CANARY_URL", "http://web:80").rstrip("/")
INTERVAL_SECONDS = int(os.environ.get("DEEP_CANARY_INTERVAL_SECONDS", "600"))
POLL_TIMEOUT_SECONDS = int(os.environ.get("DEEP_CANARY_POLL_TIMEOUT_SECONDS", "180"))
POLL_INTERVAL_SECONDS = int(os.environ.get("DEEP_CANARY_POLL_INTERVAL_SECONDS", "3"))
METRICS_PORT = int(os.environ.get("DEEP_CANARY_METRICS_PORT", "9201"))

CONFIGURED = Gauge("deep_canary_configured", "1 if DEEP_CANARY_TOKEN is set, 0 otherwise")
LAST_OK = Gauge("deep_canary_last_success", "1 if last deep canary run reached succeeded, 0 otherwise")
OK_TOTAL = Counter("deep_canary_success_total", "Total successful deep canary runs")
FAIL_TOTAL = Counter("deep_canary_failure_total", "Total failed deep canary runs")
DURATION = Gauge("deep_canary_last_duration_seconds", "Duration of last deep canary run in seconds")


def log(event: str, **fields) -> None:
    print(json.dumps({"ts": time.time(), "event": event, **fields}), flush=True)


def _request_json(method: str, url: str, token: str, payload: dict | None = None, idem_key: str | None = None) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    data = None
    if idem_key:
        headers["Idempotency-Key"] = idem_key
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"raw": body[:200]}
        return exc.code, parsed


def run_once(token: str, prompt: str = "deep canary check") -> tuple[bool, str]:
    idem_key = f"deep-canary-{uuid.uuid4()}"
    status, data = _request_json(
        "POST",
        f"{BASE_URL}/api/generate",
        token,
        payload={"prompt": prompt},
        idem_key=idem_key,
    )
    if status != 202:
        return False, f"generate_http={status}"
    if data.get("replayed") is not False:
        return False, "unexpected_replay=true"
    job_id = data.get("job_id")
    if not job_id:
        return False, "missing_job_id"

    deadline = time.time() + POLL_TIMEOUT_SECONDS
    last_status = "unknown"
    while time.time() < deadline:
        jstatus, jdata = _request_json("GET", f"{BASE_URL}/api/jobs/{job_id}", token)
        if jstatus != 200:
            return False, f"poll_http={jstatus} job_id={job_id}"
        last_status = str(jdata.get("status", "unknown"))
        if last_status == "succeeded":
            return True, f"job_id={job_id} status=succeeded idem_key={idem_key}"
        if last_status == "failed":
            return False, f"job_id={job_id} status=failed idem_key={idem_key}"
        time.sleep(POLL_INTERVAL_SECONDS)

    return False, f"job_id={job_id} timeout_last_status={last_status}"


def main() -> int:
    once = "--once" in sys.argv
    token = os.environ.get("DEEP_CANARY_TOKEN", "").strip()
    prompt = os.environ.get("DEEP_CANARY_PROMPT", "deep canary check")

    if once:
        if not token:
            log("deep_canary_fail", detail="DEEP_CANARY_TOKEN not set")
            return 1
        start = time.time()
        try:
            ok, detail = run_once(token, prompt=prompt)
        except Exception as exc:
            ok, detail = False, f"exception={type(exc).__name__}"
        elapsed = round(time.time() - start, 3)
        log("deep_canary_ok" if ok else "deep_canary_fail", duration_s=elapsed, detail=detail)
        return 0 if ok else 1

    start_http_server(METRICS_PORT)
    log("deep_canary_started", url=BASE_URL, interval_seconds=INTERVAL_SECONDS)

    if not token:
        CONFIGURED.set(0)
        LAST_OK.set(0)
        log("deep_canary_unconfigured", detail="DEEP_CANARY_TOKEN is unset; metrics exposed as unconfigured")
        while True:
            time.sleep(60)

    CONFIGURED.set(1)
    while True:
        start = time.time()
        try:
            ok, detail = run_once(token, prompt=prompt)
        except Exception as exc:
            ok, detail = False, f"exception={type(exc).__name__}"
        elapsed = round(time.time() - start, 3)
        DURATION.set(elapsed)
        if ok:
            LAST_OK.set(1)
            OK_TOTAL.inc()
            log("deep_canary_ok", duration_s=elapsed, detail=detail)
        else:
            LAST_OK.set(0)
            FAIL_TOTAL.inc()
            log("deep_canary_fail", duration_s=elapsed, detail=detail)
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
