"""Synthetic Playwright canary clicking Generate every 60s against the local web UI."""
from __future__ import annotations

import json
import os
import socket
import time
from urllib.parse import urlsplit, urlunsplit
from playwright.sync_api import sync_playwright
from prometheus_client import Counter, Gauge, start_http_server

CANARY_URL = os.environ.get("CANARY_URL", "http://web:80")
INTERVAL_SECONDS = int(os.environ.get("CANARY_INTERVAL_SECONDS", "60"))
IDEM_KEY = os.environ.get("CANARY_IDEM_KEY", "canary-fixed-key-0001")
METRICS_PORT = int(os.environ.get("CANARY_METRICS_PORT", "9200"))

LAST_OK = Gauge("canary_last_success", "1 if last canary run succeeded, 0 otherwise")
OK_TOTAL = Counter("canary_success_total", "Total successful canary runs")
FAIL_TOTAL = Counter("canary_failure_total", "Total failed canary runs")
DURATION = Gauge("canary_last_duration_seconds", "Duration of last canary run in seconds")


def log(event: str, **fields) -> None:
    print(json.dumps({"ts": time.time(), "event": event, **fields}), flush=True)


def _resolve_url(url: str) -> str:
    """Resolve hostname via system DNS so Chromium works with single-label Docker service names."""
    parts = urlsplit(url)
    if not parts.hostname:
        return url
    ip = socket.gethostbyname(parts.hostname)
    netloc = f"{ip}:{parts.port}" if parts.port else ip
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def run_once(token: str) -> tuple[bool, str]:
    target_url = _resolve_url(CANARY_URL)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(target_url, wait_until="networkidle", timeout=15000)
            page.fill("#token", token)
            page.fill("#prompt", "canary check")
            page.fill("#idem-key", IDEM_KEY)
            page.click("#generate-btn")
            http_status = ""
            deadline = time.time() + 15
            while time.time() < deadline:
                http_status = (page.text_content("#http-status") or "").strip()
                if http_status and http_status not in ("—", "…", "-", "..."):
                    break
                time.sleep(0.25)
            job_id = (page.text_content("#job-id") or "").strip()
            if http_status == "202" and job_id and job_id != "—":
                return True, f"http={http_status} job_id={job_id}"
            msg = (page.text_content("#status-message") or "").strip()
            return False, f"http={http_status} msg={msg}"
        finally:
            browser.close()


def main() -> None:
    token = os.environ.get("DEMO_TOKEN_B", "")
    if not token:
        raise SystemExit("DEMO_TOKEN_B environment variable is required")

    start_http_server(METRICS_PORT)
    log("canary_started", url=CANARY_URL, interval_seconds=INTERVAL_SECONDS, idem_key=IDEM_KEY)

    while True:
        start = time.time()
        try:
            ok, detail = run_once(token)
        except Exception as exc:
            ok, detail = False, f"exception={type(exc).__name__}"
        elapsed = round(time.time() - start, 3)
        DURATION.set(elapsed)
        if ok:
            LAST_OK.set(1)
            OK_TOTAL.inc()
            log("canary_ok", duration_s=elapsed, detail=detail)
        else:
            LAST_OK.set(0)
            FAIL_TOTAL.inc()
            log("canary_fail", duration_s=elapsed, detail=detail)
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
