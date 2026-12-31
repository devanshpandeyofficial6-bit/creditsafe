# Step 4 — 5 Workers vs 20 Workers Comparison (50 Distinct Synthetic Users)

Both runs used identical conditions: 50 freshly seeded synthetic users (`10` credits each, tokens only in gitignored `.loadtest_tokens.json`, deleted immediately after each run), `loadtest/generate_50users.js` hitting `POST http://api:8000/api/generate` (bypassing single-IP Nginx rate limit so all 50 distinct users submitted 1 job each; Nginx per-IP throttling is separately proven in `step4_k6_after_ratelimit.txt` and `step4_scraping_test.txt`).

## Before / After Table

| Metric | 5 Workers (`step4_50users_generate_and_drain.txt`) | 20 Workers (`step4_50users_20workers_and_drain.txt`) | Change |
| --- | --- | --- | --- |
| Running RQ workers | `5` | `20` | `4×` |
| Jobs submitted (`HTTP 202`) | `50 / 50` (`0%` failed) | `50 / 50` (`0%` failed) | Same |
| API `http_req_duration` min / avg / med | `1.12s` / `1.88s` / `1.98s` | `408.29ms` / `1.13s` / `956.68ms` | Improved avg/med |
| API `http_req_duration` **p95** / max | **`2.01s`** / `2.01s` | **`2.05s`** / `2.16s` | **Unchanged (~2.0s)** |
| Peak queued observed | **`45`** *(polled at `+4.1s`, 5 already running)* | **`30`** *(polled at `+4.0s`, 20 already running)* | `-15` (-33.3%) |
| **Queue drain time** | **`667.5s` (`11m 07.5s`)** | **`197.3s` (`3m 17.3s`)** | **`-470.2s` (3.38× faster)** |
| Succeeded / Failed / Unfinished | `50` / `0` / `0` | `50` / `0` / `0` | Same |
| Unreconciled jobs | `0` | `0` | Same |
| Alerts during drain | `CreditsUnreconciled` `pending` (`value=3` at `+651.2s`, cleared before `firing`) | **None (`0` pending, `0` firing)** | Cleared |

## Scraping Tests Summary

| Test | Target | Rate-Limit Label | Requests | Status Counts | Leaked `200` |
| --- | --- | --- | --- | --- | --- |
| Unauthenticated scraping (`step4_scraping_test.txt`) | `http://127.0.0.1:18080` | Nginx `10r/s`, `burst=20 nodelay`, HTTP `429` | `120` (10 concurrent) | `401`: `24`, `429`: `96` | `0` |
| Authenticated scraping (`step4_50users_20workers_and_drain.txt`) | `http://127.0.0.1:18080` (User B targeting User A's real job ID + random UUIDs) | Nginx `10r/s`, `burst=20 nodelay`, HTTP `429` | `100` (10 concurrent) | `404`: `31`, `429`: `69` | `0` |

## Findings Notes

- **Queue capacity was the first bottleneck**, with 5 workers handling 50 jobs (taking `11m 07.5s` and pushing the final 3 jobs past the 10-minute sweeper threshold into `CreditsUnreconciled` `pending`). Scaling to 20 workers cut drain time to `3m 17.3s` with zero alerts.
- **Open limitation — API accept latency (`p95 ≈ 2.0s`):** API `p95` was `2.01s` (5 workers) and `2.05s` (20 workers) just to accept a `POST /api/generate` job (`HTTP 202`). Adding workers did **not** fix API accept latency. Not yet investigated; listed as an open limitation.

## Follow-Up — Real `k6` `POST /api/generate` Before vs After `psycopg-pool==3.3.4` (`evidence/r02_k6_p95_before_after_pool.txt`)

*Note: `evidence/h10_generate_p95_investigation.txt` was a DB-call microbenchmark, not HTTP `k6` latency. Below are controlled back-to-back `k6` (`grafana/k6:0.55.2`, `50` VUs, `1` iter each, empty queue, `20` workers, `1` uvicorn worker) measurements:*

| Metric | BEFORE (unpooled `psycopg.connect()`) | AFTER (`psycopg-pool==3.3.4`) | Change |
| --- | --- | --- | --- |
| Jobs submitted (`HTTP 202`) | `50 / 50` (`0%` failed) | `50 / 50` (`0%` failed) | Same |
| `http_req_duration` min / avg / med | `749.95ms` / `1.16s` / `1.19s` | `90.27ms` / `511.53ms` / `519.91ms` | `-55.9%` avg |
| `http_req_duration` **p(95)** / max | **`1.33s`** / `1.33s` | **`788.31ms`** / `793.91ms` | **`-40.7%` p95** |
| Throughput (`http_reqs`) | `37.15 req/s` | `62.61 req/s` | `+68.5%` |
