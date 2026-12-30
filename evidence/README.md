# Evidence Index

All screenshots in this directory are unmodified originals captured from the local `creditsafe` stack. No images have been edited or mocked.

> **Important notes**
> - `PENDING` (amber) is **not** `FIRING` (red). In Prometheus, an alert with `for: 1m` stays `PENDING` until the condition holds continuously for 1 minute. Screenshots `06` and `07` show `NoWorkers` in `PENDING` state only.
> - The earlier red `NoWorkers` alert reported during initial setup was a **false alarm**: the `sweeper` container could not resolve/reach `db` (DNS failure), so `workers_alive` could not be properly reported/maintained as expected. That earlier screenshot is not stored in this folder; if kept for audit, label it explicitly as a false alarm.

## Screenshots

| # | File | What it shows | State / Verdict |
| --- | --- | --- | --- |
| 01 | `01_prometheus_targets_up_baseline.png` | Prometheus `/targets`: `api` (`http://api:8000/metrics`) and `sweeper` (`http://sweeper:9100/metrics`) both `UP`. | Baseline healthy |
| 02 | `02_compose_ps_sweeper_db_and_smoke_pass.png` | PowerShell: `docker compose ps` (all services up, `db`/`redis` healthy, `api` mapped `127.0.0.1:18000->8000/tcp`, `prometheus` `127.0.0.1:9090->9090/tcp`), `sweeper` DB check prints `OK`, and `tests/smoke.py` prints `PASS` for all 5 checks (no double charge, user B cannot read A's job, job succeeded, job failed, failed job refunded). | PASS |
| 03 | `03_prometheus_alerts_all_inactive_baseline.png` | Prometheus `/alerts` baseline: `Inactive (4)`, `Pending (0)`, `Firing (0)`. Rules `CreditsUnreconciled`, `NoWorkers`, `ApiDown`, `HighErrorRate` all green/inactive. | Baseline healthy |
| 04 | `04_ledger_after_smoke_and_stop_workers.png` | PowerShell: `smoke.py` PASS, `psql` query on `ledger` showing 6 rows (grants of 100 for users 1 & 2, `reserve -1` + `settle 0` for succeeded job `f6949794-...`, `reserve -1` + `release +1` for failed job `b268a335-...`), then `docker compose stop worker` stopping all 5 worker containers. | PASS (ledger reconciled) |
| 05 | `05_prometheus_targets_up_during_worker_stop.png` | Prometheus `/targets`: `api` (`1/1 up`) and `sweeper` (`1/1 up`) remain `UP` while workers are stopped. | Healthy scrape targets |
| 06 | `06_prometheus_alert_noworkers_pending_not_firing.png` | Prometheus `/alerts`: `Inactive (3)`, `Pending (1)`, `Firing (0)`. `NoWorkers` (`workers_alive == 0`, `for: 1m`) is **PENDING** (amber), value `0`, active since `2026-12-30T19:40:50.09607555Z`. | **PENDING — NOT FIRING** |
| 07 | `07_side_by_side_noworkers_pending_and_workers_stopped.png` | Side-by-side capture (01:12 IST, 31-12-2026): Prometheus `NoWorkers` in `PENDING` state next to PowerShell showing ledger rows and `docker compose stop worker` (5/5 stopped). | **PENDING — NOT FIRING** |
| 08 | `08_workers_restarted.png` | PowerShell: `docker compose stop worker` (5/5 stopped) followed by `docker compose start worker` (`db` and `redis` healthy, `worker-1`..`worker-5` started). | Recovered |
| 09 | `09_side_by_side_alerts_recovered_after_worker_start.png` | Side-by-side capture (01:13 IST, 31-12-2026): Prometheus `/alerts` back to `Inactive (4)`, `Pending (0)`, `Firing (0)` next to PowerShell showing `worker-1`..`worker-5` started. | Recovered |
| 10 | `10_noworkers_firing.png` | Test 1: Prometheus `/alerts` after `docker compose stop worker` at `2026-12-30T20:46:34Z`. `NoWorkers` (`workers_alive == 0`, `for: 1m`) in **FIRING** (red) state (`Inactive (3)`, `Pending (0)`, `Firing (1)`), `Active Since: 2026-12-30T20:46:50.09607555Z`, `Value: 0`. | **PASS (FIRING confirmed)** |
| 11 | `11_noworkers_resolved.png` | Test 1: Prometheus `/alerts` after `docker compose start worker` at `2026-12-30T20:48:48Z`, captured at `2026-12-30T20:49:22Z`. All 4 alerts back to `Inactive (4)`, `Pending (0)`, `Firing (0)`. | **PASS (Resolved)** |
| 12 | `12_web_ui_loaded.png` | Step 2: `http://127.0.0.1:18080/` loaded via Nginx (HTTP 200, strict CSP, no tokens shown). Credentials, Generate Job, and Result sections rendered cleanly. | **PASS** |
| 13 | `13_canary_failing_broken_config.png` | Step 2: Prometheus `/alerts` after breaking `web/config.js` (`apiBase: "/broken-api"`). `CanaryFailing` (`canary_last_success == 0`, `for: 1m`) in **FIRING** (red) state (`Inactive (5)`, `Pending (0)`, `Firing (1)`), `Active Since: 2026-12-30T21:01:50.09607555Z`, `Value: 0`. | **PASS (99.3s to FIRING)** |
| 14 | `14_canary_failing_localhost_config.png` | Fix 2: Prometheus `/alerts` after setting `apiBase: "http://localhost:8000/api"` in `web/config.js`. Request blocked by CSP (`connect-src 'self'`). `CanaryFailing` in **FIRING** (red) state (`Inactive (5)`, `Pending (0)`, `Firing (1)`), `Active Since: 2026-12-30T21:11:05.09607555Z`, `Value: 0`. | **PASS (102.4s to FIRING)** |
| 15 | `15_high_auth_failure_rate_firing.png` | Step 4: Prometheus `/alerts` after k6 50-user load & scraping test. `HighAuthFailureRate` (`sum(rate(http_requests_total{status="401"}[1m])) > 5`, `for: 30s`) in **FIRING** (red) state (`Inactive (7)`, `Pending (0)`, `Firing (1)`), `Active Since: 2026-12-30T21:47:05.09607555Z`, `Value: 9.146`. | **PASS (FIRING confirmed)** |
| 16 | `16_grafana_dashboard.png` | Live Grafana `11.3.1` dashboard **CreditSafe Studio Overview** (`Last 3 hours`, `127.0.0.1:3000`): Request Rate (real 401/202/200/404 spikes), API Response Time (`p95` ~2.3–2.4s spikes), Queue Length (~45 then ~30 draining to 0), Job Failures (`4`), Worker Health (`20` green), and 5xx Error Rate (`No data` — zero 5xx series recorded). | **PASS (live data)** |

## Command Outputs

| File | Description |
| --- | --- |
| `step1_compose_ps.txt` | Output of `docker compose ps` captured after organizing Step 1 evidence. |
| `step1_git_diff_stat.txt` | Note: repo was initialized in Step 1 (no prior git history). |
| `test2_chaos_timeline.txt` | Test 2 (chaos) timestamped timeline: `smoke.py` start, 2 `PASS` lines, `docker compose kill worker`, 30s wait, `docker compose up -d worker`, completion time. |
| `test2_chaos_smoke.txt` | Full stdout of `docker compose exec -T api python -u tests/smoke.py` during Test 2 (all 5 `PASS` lines). |
| `test2_chaos_smoke.stderr.txt` | Stderr of `smoke.py` during Test 2 (empty). |
| `test2_sweeper_worker_logs.txt` | `docker compose logs --since 20m sweeper worker` showing `job_recovered` emitted by `sweeper-1` for both killed jobs (`88a14863-...` and `e7c31e6e-...`), followed by `job_succeeded` and `job_retry` -> `job_failed`. |
| `test2_ledger.txt` | `psql` output of `select * from ledger order by id` after Test 2 (10 rows; both Test 2 jobs reconciled with exactly one `settle` or `release`). |
| `step2_check_frontend.txt` | Output of `python scripts/check_frontend.py` (`PASS: checked 5 file(s) in web/...`). |
| `step2_canary_break_test.txt` | Clean break/restore test of `web/config.js`: break timestamp, canary `HTTP 405` failure logs, `CanaryFailing` `FIRING` at +99.3s, restore timestamp, resolved timestamp, and `canary_ok` recovery log. |
| `fix1_nginx_resolver_test.txt` | Fix 1: `web/nginx.conf` dynamic `resolver 127.0.0.11 valid=10s;` test — after `docker compose up -d --force-recreate api` + 20s wait, `http://127.0.0.1:18080/api/credits` returned HTTP `401` (`{"detail":"unauthorized"}`), not `502`. |
| `fix2_localhost_break_test.txt` | Fix 2: `apiBase: "http://localhost:8000/api"` — `check_frontend.py` failed (exit 1), Playwright confirmed browser blocked by CSP (`connect-src 'self'`), `CanaryFailing` fired at +102.4s, restored `"/api"` and resolved cleanly with `canary_ok`. |
| `step3_gitleaks_main.txt` | Step 3: `gitleaks v8.21.2` scan of `main` full git history with `.gitleaks.toml` (`allowlist` scoped strictly to non-secret `^canary-fixed-key-0001$`) — exit `0`, `no leaks found`. |
| `step3_pip_audit.txt` | Step 3: `pip-audit 2.7.3` scan — `requirements.txt` exit `1` (7 known vulnerabilities in transitive `starlette 0.38.6` from `fastapi==0.115.0`); `canary/requirements.txt` exit `0` (`No known vulnerabilities found`). |
| `step3_fake_secret_blocked.txt` | Step 3: Throwaway branch `test/fake-secret-blocked` (`eb81f86`, NEVER merged into `main`) with synthetic `ghp_` fake token — `gitleaks v8.21.2` exited `1` (`BLOCKED`, `RuleID: github-pat`, `Secret: REDACTED`). |
| `step3_upgrade_fastapi_starlette.txt` | Step 3 (Sub-step 4): Pinned `fastapi==0.165.2` + `starlette==1.10.0` (resolved `pydantic==2.14.4`), rebuilt stack, verified `/metrics` HTTP `200`, `canary_ok` (no `web` restart needed thanks to Fix 1), and `pip-audit 2.7.3 --strict` exited `0` (`No known vulnerabilities found`) for both `requirements.txt` and `canary/requirements.txt`. |
| `step3_smoke_after_upgrade.txt` | Step 3 (Sub-step 4): `tests/smoke.py` after upgrade — all 5 `PASS` lines, exit `0`. |
| `step4_k6_baseline.txt` | Step 4: k6 50-VU 30s baseline (no Nginx rate limit) — `3,422` reqs (`112.80/s`), `3,422` `401`s reached FastAPI+DB, `0` `429`s, avg `340.09ms`, p95 `472.73ms`. |
| `step4_k6_after_ratelimit.txt` | Step 4: k6 50-VU 30s with Nginx rate limit (`10r/s`, `burst=20 nodelay`, HTTP `429`) — `14,643` reqs (`486.68/s`), `320` `401`s reached FastAPI+DB (**90.6% reduction**), `14,323` `429`s blocked at Nginx, avg `1.66ms`, p95 `2.25ms`. |
| `step4_scraping_test.txt` | Step 4: `scripts/scrape_test.py` (120 concurrent reqs across `/api/jobs/<uuid>` and `/api/credits` on `127.0.0.1:18080`) — `96` HTTP `429`s, `24` `401`s, `0` HTTP `200` leaks, exit `0`. |
| `step4_50users_generate_and_drain.txt` | Step 4 (50 distinct synthetic users, 5 workers): `scripts/seed_loadtest_users.py` seeded 50 users (10 credits each, tokens in gitignored `.loadtest_tokens.json`, deleted after test). k6 `generate_50users.js` submitted 50 `POST /api/generate` (`50/50` HTTP `202`, `avg=1.88s`, `p95=2.01s`). Peak queued observed: `45` (polled at `+4.1s`). Queue drained in **`667.5s` (`11m07.5s`)**: `50 succeeded`, `0 failed`, `0 unfinished`, `UNRECONCILED_JOBS: 0`. Alert recorded: `CreditsUnreconciled` entered **`pending`** (`value=3`, `activeAt=2026-12-30T21:59:35Z`) when the last 3 jobs crossed the 10-minute sweeper threshold, then cleared before `firing`. |
| `step4_50users_20workers_and_drain.txt` | Step 4 (50 distinct synthetic users, **20 workers**): identical test with fresh 50 synthetic users (token file deleted after). `50/50` HTTP `202`, `avg=1.13s`, **`p95=2.05s`**. Peak queued observed: **`30`** (polled at `+4.0s`). Queue drained in **`197.3s` (`3m17.3s`)**: `50 succeeded`, `0 failed`, `0 unfinished`, `UNRECONCILED_JOBS: 0`, **0 alerts**. Includes **authenticated scraping test** (100 concurrent GETs by User B against User A's real job ID + random UUIDs via `127.0.0.1:18080`): `429`: `69`, `404`: `31`, `leaked_200`: `0`. |
| `step4_20workers_comparison.md` | Step 4: Side-by-side 5 vs 20 workers table, unauthenticated + authenticated scraping summary, and findings notes (queue capacity bottleneck resolved; `p95 ≈ 2.0s` API accept latency listed as an open limitation). |
| `step5_db_security_test.txt` | Step 3 (DB RLS/RBAC test): `python tests/test_db_security.py` — all 5 `PASS` checks confirming `api` role cannot read another user's `jobs`/`ledger` rows, grant credits, or `UPDATE`/`DELETE` `ledger` (rolled back cleanly, exit `0`). |
| `step5_request_id_trace.txt` | Logging-only `request_id` correlation proof: `tests/smoke.py` exit `0` (5/5 `PASS`) + matched API (`job_created` + `request` sharing `request_id=006bc7ab-...` and `job_id=97fd812a-...`) and worker log lines (`attempt 1 → retry → attempt 2 → retry → attempt 3 → job_failed`). |

## Not Yet Captured / Untested

- GitHub Actions runs (`52842861478` on `main`, `52844703725` / `52845203368` on `test/fake-secret-blocked`) — still `queued` due to active `githubstatus.com` incident (`Run start delays for Actions runners`).
- Trivy image scan output (configured in `.github/workflows/ci.yml` pinned to `v0.76.2`; waiting for GH Actions runner).
- Documentation set under `docs/` (Step 5).
