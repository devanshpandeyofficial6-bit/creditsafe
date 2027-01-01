# Test Report — CreditSafe Studio (Load & Security Methodology & Results)

All numbers below come strictly from evidence files committed in this repository. No values are extrapolated or fabricated.

## 1. Environment & Methodology
- **Stack:** Local Docker Desktop on Windows running Nginx (`1.27.3-alpine`), Anubis (`v1.25.0`), optional Cloudflare Tunnel (`cloudflare/cloudflared:2026.2.0`), FastAPI + `uvicorn` (`1` worker), PostgreSQL (`16-alpine`), Redis (`7-alpine`, `requirepass`), RQ workers (`20` replicas, `default_worker_ttl=60s`), `sweeper` (`HEARTBEAT_MAX_AGE_SECONDS=90`), Prometheus (`v2.54.1`, `16` rules), Alertmanager (`v0.27.0`), `alert-logger` (Discord webhook), and Grafana (`11.3.1`).
- **Load tool:** `grafana/k6:0.55.2` on Docker network `creditsafe_default`.
- **Synthetic data only:** All tests use freshly generated synthetic users/tokens (never printed or committed).

## 2. Load & Performance Results

### 2.1 Nginx Rate Limiting (`50` VUs, `30s`)
| Run | Total Requests | Reached FastAPI+DB (`401`) | Blocked at Nginx (`429`) | Avg / p95 | Evidence |
| --- | --- | --- | --- | --- | --- |
| Baseline (no limit) | `3,422` (`112.80/s`) | `3,422` | `0` | `340.09ms` / `472.73ms` | `evidence/step4_k6_baseline.txt` |
| After Nginx `10r/s`, `burst=20` | `14,643` (`486.68/s`) | `320` (**-90.6%**) | `14,323` | `1.66ms` / `2.25ms` | `evidence/step4_k6_after_ratelimit.txt` |

### 2.2 Queue Capacity (`50` Distinct Synthetic Users, `1` Job Each)
| Workers | Submitted (`202`) | Peak Queued | Queue Drain Time | Alerts | Evidence |
| --- | --- | --- | --- | --- | --- |
| `5` | `50 / 50` | `45` | `667.5s` (`11m 07.5s`) | `CreditsUnreconciled` `pending` (`value=3`) | `evidence/step4_50users_generate_and_drain.txt` |
| `20` | `50 / 50` | `30` | `197.3s` (`3m 17.3s`, **3.38x faster**) | None (`0`) | `evidence/step4_50users_20workers_and_drain.txt` |

### 2.3 Connection Pooling `p95` (`k6`, `50` VUs, `1` Iter Each, Empty Queue, `3×` Each Way)
From `evidence/t05_k6_p95_3x_before_after.txt` (superseding the single-run `r02` claim):

| Run | Unpooled (`psycopg.connect`) | Pooled (`psycopg-pool==3.3.4`) |
| --- | --- | --- |
| #1 | `p95=1.19s`, `avg=1.04s`, `41.61/s` | `p95=1.25s`, `avg=889.93ms`, `38.86/s` |
| #2 | `p95=979.18ms`, `avg=865.56ms`, `50.50/s` | `p95=808.53ms`, `avg=716.06ms`, `60.67/s` |
| #3 | `p95=803.1ms`, `avg=707.87ms`, `61.52/s` | `p95=1.02s`, `avg=898.37ms`, `48.26/s` |
| **3-run Mean** | **`p95 ≈ 991ms`**, **`avg ≈ 871ms`**, **`51.2/s`** | **`p95 ≈ 1.03s`**, **`avg ≈ 835ms`**, **`49.3/s`** |

**Conclusion:** Overlapping variance shows **no clear HTTP `p95` improvement** from connection pooling alone while running `1` `uvicorn` worker. Adding `uvicorn` workers requires multiprocess Prometheus metrics first (`PROMETHEUS_MULTIPROC_DIR`).

## 3. Security & Reliability Test Results

| Test | Result | Evidence |
| --- | --- | --- |
| PostgreSQL `api`-role RLS/RBAC | **5/5 PASS** (no cross-user read, no `grant`, no `UPDATE`/`DELETE` ledger) | `evidence/step5_db_security_test.txt` |
| `users` table hardening (`SECURITY DEFINER`) | **PASS** (`api` denied `SELECT users`, allowed `lookup_user_id()`) | `evidence/h01_users_lookup_hardening.txt` |
| Per-user cap of 3 active jobs | **PASS** (replay `202`, 4th distinct `429`, balance unchanged) | `evidence/h03_per_user_cap.txt` |
| RBAC (`user` vs `admin`) | **PASS** (unauth `401`, user `403`, admin `200`, alerts loaded) | `evidence/h04_roles_and_admin_endpoint.txt` |
| Internal worker prompt isolation | **4/4 PASS** (absent from `web/`, API, logs) | `evidence/h05_proprietary_prompt_isolation.txt` |
| `argon2` login, sessions, logout, uniform `401` lockout | **7/7 PASS** (uniform `401 "invalid credentials"` + `_DUMMY_HASH` on locked path) | `evidence/h12_argon2_login_sessions.txt`, `tests/test_auth.py` |
| Idempotency `409` on prompt mismatch | **PASS** (same prompt `202 replayed=True`, different prompt `409`, no extra charge) | `evidence/t01_idempotency_409_test.txt` |
| Strict `/api/auth/login` rate limit (`1r/s`, `burst=5`) | **PASS** (`{401: 6, 429: 14}` on both `18080` and internal `8081`) | `evidence/t02_login_rate_limit_test.txt` |
| Redis password (`requirepass`) | **PASS** (unauth `PING` → `NOAUTH`; auth `PING` → `PONG`) | `evidence/h21_redis_password.txt` |
| `/certs/server.key` & `/nginx.conf` exposure (`H-15`) | **PASS** (after fix: `404` on `18080`, `18443`, and public hostname) | `evidence/r08_nginx_certs_exposure_fix.txt` |
| Scraping tests (unauth & auth) | **PASS** (`0` HTTP `200` leaks; `429` enforced) | `evidence/step4_scraping_test.txt`, `evidence/step4_50users_20workers_and_drain.txt` |
| Two-client rate limit (`creditsafe_anubis_edge`) | **PASS (direct)** / **Header forwarding verified** (Test A: Client A `429`, Client B `10/10` `401`; Test B: distinct `X-Real-IP` logged) | `evidence/t03_two_client_anubis_rate_limit.txt` |
| Cloudflare Tunnel + WAF rate limit (`creditsafe.dpdns.org`) | **PASS** (`20` `401`, `20` Cloudflare `429` `error code: 1015`; `r12` confirms `20` `ratelimit` blocks + `1` `firewallManaged` block on outside `POST /`; Bot Fight Mode enabled, effect untested) | `evidence/r10_cloudflare_tunnel_burst.txt`, `evidence/r11_cloudflare_waf_retest.txt`, `evidence/r12_cloudflare_security_events_sanitized.json` |
| `NoWorkers` stop & kill + Discord alerts (`H-14`) | **PASS** (`stop`: fired `103.7s`; `kill`: fired `163.3s`; Discord HTTP `204`) | `evidence/h22_noworkers_stop_and_kill_test.txt` |
| `QueueBacklog` & `HighJobFailureRate` alerts (`H-16`) | **PASS** (`QueueBacklog` fired `160.5s`, resolved; `HighJobFailureRate` fired `411.1s` at `25%`) | `evidence/r09_alerts_backlog_and_failure_test.txt`, `evidence/23_*.png`, `evidence/24_*.png`, `evidence/25_*.png` |
| Refund SQL scratch-DB test | **PASS** (dry-run rollback clean, commit `INSERT 0 2`, repeat **`INSERT 0 0`**) | `evidence/r01_refund_sql_test.txt` |
| GitHub `production` deploy approval workflow | **PASS (dry-run only)** — paused `waiting` until approved, then `success` in `6s` | `evidence/t04_deploy_approval_dryrun.txt` |

## 4. Known Limitations
- Bot Fight Mode on Cloudflare is enabled, **effect untested**.
- Connection pooling showed no clear HTTP `p95` improvement across `3×` runs each way while running `1` `uvicorn` worker.
- Stricter `/api/auth/login` rate limit reduces single-IP deliberate lockout but does not eliminate distributed-IP lockout.
- `deploy.yml` is a dry-run workflow only (no cloud host attached).
- `ENABLE_DEMO_TOKENS=false` rejects static demo bearer tokens while preserving `argon2id` `auth_sessions` (`evidence/t06_demo_token_flag_test.txt`).
- Cloudflare Free-plan Bot Fight Mode did not challenge 6 simple scripted HTTP requests (`evidence/t07_bot_fight_mode_test.txt`; `cf-mitigated=None`). Deploying a Cloudflare Custom WAF rule (`Managed Challenge` on empty UA, `curl/`, `python-requests`, `headlesschrome`, `wget/`) immediately challenged all 5 matching requests (`HTTP 403`, `cf-mitigated=challenge`) while allowing a normal Chrome UA (`200`, `cf-mitigated=None`) (`evidence/t10_cloudflare_custom_waf_bot_rule_test.txt`).
- Scaling `api` to `uvicorn --workers 4` with `PROMETHEUS_MULTIPROC_DIR` + `MultiProcessCollector` kept `/metrics` monotonic across 5 scrapes (`evidence/t08_multiworker_and_user_rl_test.txt`) and lowered warm `k6` `p95` from `~1.03s` (`49.3 req/s`, `1` worker) to **`460.48ms` / `385.3ms` (`102.6–118.3 req/s`, runs #2–#3; cold-pool run #1 was `1.08s`)** (`evidence/t09_k6_p95_4workers_3x.txt`).
- Redis per-user `POST /api/generate` rate limit (`10/10s` per `user_id`) returned `[202×10, 429×4]` with zero extra charge (`evidence/t08_multiworker_and_user_rl_test.txt`).
