#!/usr/bin/env python3
"""Self-targeted scraping/enumeration test against the local Nginx proxy (127.0.0.1:18080)."""
from __future__ import annotations

import collections
import concurrent.futures
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE_URL = "http://127.0.0.1:18080"
TOTAL_REQUESTS = 120
WORKERS = 10


def fetch_one(i: int) -> int:
    if i % 2 == 0:
        url = f"{BASE_URL}/api/jobs/{uuid.uuid4()}"
    else:
        url = f"{BASE_URL}/api/credits"
    req = urllib.request.Request(url, headers={"User-Agent": "creditsafe-scrape-test/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return 0


def main() -> int:
    start = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        codes = list(pool.map(fetch_one, range(TOTAL_REQUESTS)))
    elapsed = round(time.time() - start, 3)
    counts = collections.Counter(codes)
    print(json.dumps({
        "target": BASE_URL,
        "total_requests": TOTAL_REQUESTS,
        "concurrency": WORKERS,
        "elapsed_s": elapsed,
        "status_counts": {str(k): v for k, v in sorted(counts.items())},
        "blocked_429": counts.get(429, 0),
        "leaked_200": counts.get(200, 0),
    }, indent=2))
    # Fail if any unauthenticated scrape returned 200
    if counts.get(200, 0) > 0:
        print("FAIL: unauthenticated scrape returned HTTP 200!")
        return 1
    if counts.get(429, 0) == 0:
        print("WARN: no HTTP 429 responses observed (rate limit may not have triggered)")
        return 1
    print(f"PASS: scraper blocked with {counts.get(429, 0)} HTTP 429 responses, 0 HTTP 200 leaks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
