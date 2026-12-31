# AI Usage Log

This document records how AI tools were used on `creditsafe` and what was verified directly against the running stack and repository evidence.

## Tools Used

- **Claude:** planning, prompt design, review checklists, and first version of the API, worker, sweeper, database schema (`db/init.sh`), and initial Prometheus monitoring config.
- **Antigravity (Gemini Helium):**
  - Organized and indexed original evidence screenshots (`evidence/README.md`).
  - Executed live `NoWorkers` firing/resolved test and chaos (`kill worker`) test without code changes.
  - Built `web/` (Nginx proxy, `config.js`, CSP, `textContent`-only UI), `scripts/check_frontend.py`, and `canary/` (Playwright synthetic canary + alerts); executed broken `config.js` tests (`/broken-api` and `http://localhost:8000/api` CSP block).
  - Applied Nginx dynamic DNS resolver (`resolver 127.0.0.11 valid=10s;`).
  - Created SHA-pinned `.github/workflows/ci.yml` (`frontend-check`, `gitleaks`, `pip-audit`, `trivy`), minimal `.gitleaks.toml`, and ran throwaway branch fake-secret block proof.
  - Upgraded `fastapi==0.165.2` + `starlette==1.10.0` to clear 7 `starlette` CVEs found by `pip-audit 2.7.3 --strict`.
  - Built k6 load tests (`loadtest/baseline.js`, `loadtest/generate_50users.js`), `scripts/seed_loadtest_users.py`, `scripts/scrape_test.py`, Nginx rate limits (`10r/s`, `burst=20 nodelay`, `429`), abuse alerts, and executed 5-worker vs 20-worker comparisons plus authenticated scraping test.
  - Added localhost-only Grafana provisioning (`monitoring/grafana/`), `tests/test_db_security.py`, and `docs/` set (`findings_register.md`, `postmortem.md`, `runbook.md`, `release-gates.md`, `architecture.md`, `agent_audit.md`), plus updated `README.md`.
  - Upgraded `canary/Dockerfile` to `mcr.microsoft.com/playwright/python:v1.66.0-noble` + `apt-get upgrade -y` + `setuptools==84.2.1` + `virtualenv==21.18.1`, then uninstalled `virtualenv` and `pip` to remove vendored `setuptools 70.3.0` (clearing all Trivy `HIGH` CVEs with zero suppressions).
  - Added `_resolve_url()` in `canary/canary.py` for Chromium 15x single-label Docker DNS (`F-17`), logging-only `request_id` on `job_created`/`enqueue_failed`, read-only `GET /api/ledger`, original `web/flow.svg`, restyled `web/` UI with tagline & header polish, cache-busting, and `Cache-Control: no-cache`.
  - Executed scripted (`urllib`) and headless Playwright audit probes (`docs/agent_audit.md`, `evidence/task2_audit_probes.txt`) after the interactive browser subagent hit a safety-filter false positive.
  - Closed direct `api` host port `127.0.0.1:18000` (`F-18`) and documented that adding `uvicorn` workers requires multiprocess Prometheus metrics first (`F-07`).
  - Implemented `hardening` branch items: (1) `SECURITY DEFINER` `lookup_user_id` + `REVOKE SELECT ON users FROM api` + repeatable migration runner (`db/zz_run_migrations.sh`), (3) per-user cap of 3 active jobs (`429`), (4) `user`/`admin` roles + read-only `/api/admin/summary` (`403`) + admin alerts, (5) fictional worker-only internal prompt + isolation test, (6) `SweeperFailing`/`SweeperDown` alerts + `NoWorkers` stale-sweeper guard, (7) Alertmanager `v0.27.0` → local `alert-logger` (no person notified), (8) local HTTPS `127.0.0.1:18443` with gitignored self-signed cert, (9) real non-destructive rollback drill, (10) `psycopg-pool==3.3.4` after measuring connect overhead.
  - Added follow-up `hardening` branch items: deep canary (`canary/deep_canary.py` + `scripts/seed_deep_canary.py` + alerts), `argon2-cffi==25.1.0` login/sessions/logout/lockout (`db/migrations/003_auth_sessions.sql` + `tests/test_auth.py`), pinned `ghcr.io/techarohq/anubis:v1.25.0` PoW bot-challenge proxy (`monitoring/anubis/botPolicy.yaml`), optional Discord webhook forwarding inside `alert-logger/server.py` (never logs URL), dry-run deployment approval workflow (`.github/workflows/deploy.yml`), completed unauthenticated browser audit retry (`docs/agent_audit.md` + `evidence/22_browser_audit_anubis_challenge.png`), and isolated fresh-clone verification (`evidence/h19_fresh_clone_test.txt`).
  - Review-fix pass (`review-fixes` branch; new Claude session reviewed the repo and wrote the prompt; Antigravity implemented and tested):
    - Fix 1 (`699c52f`): Rewrote `docs/postmortem.md` refund SQL to use `jobs.created_at` (no `ledger.created_at`), lock candidate jobs (`FOR UPDATE`), mark `queued`/`running` jobs `failed`, rely on existing unique constraints (removed `refund_key`), and verified dry-run/commit/idempotency on a scratch DB (`evidence/r01_refund_sql_test.txt`).
    - Fix 2 (`78e73ae`): Replaced microbenchmark-only `p95` claim with controlled back-to-back `k6` `POST /api/generate` tests (`evidence/r02_k6_p95_before_after_pool.txt`: unpooled `p95=1.33s` → pooled `p95=788.31ms`).
    - Fix 3 (`b1cee09`): Removed spoofable `CreditSafe-Canary/1.0` User-Agent `ALLOW` rule from `monitoring/anubis/botPolicy.yaml` and verified it is now challenged (`evidence/r03_anubis_no_ua_bypass.txt`).
    - Fix 4 (`76e38e5`): Verified Anubis overwrites `X-Real-IP`, pinned `anubis` (`10.250.0.10`) and `web` (`10.250.0.20`) on `anubis_edge`, configured Nginx `set_real_ip_from 10.250.0.10; real_ip_header X-Real-IP;`, and verified direct spoofed headers are ignored (`evidence/r04_anubis_real_ip_test.txt`).
    - Fix 5 (`bac16a0`): Reconciled stale docs across `README.md`, `docs/postmortem.md`, `docs/release-gates.md`, `docs/runbook.md`, and `docs/findings_register.md` (Alertmanager, 14 alert rules, Anubis, port 18000, deep canary, CI).
    - Fix 6 (`0466e9b`): Split `docs/architecture.md` into two Mermaid diagrams (system architecture + security trust boundaries with assets, threats, controls, and evidence).
    - Fix 7 (`4075f60`, `bc1e0b8`): Added Grafana `Job Failure Rate (% of finished, 1h)` panel handling zero finished jobs (`monitoring/grafana/provisioning/dashboards/creditsafe.json`, `evidence/r07_grafana_failure_rate_panel.txt`).
    - Follow-up security fixes (`H-15` + uniform login `401`): Blocked `/certs/` and `/nginx.conf` in `web/nginx.conf` with `return 404;`, regenerated self-signed TLS cert (`evidence/r08_nginx_certs_exposure_fix.txt`), updated `app/api.py` and `tests/test_auth.py` to return uniform `401 "invalid credentials"` with `_DUMMY_HASH` verification on locked logins, and updated `README.md` Known Limitations (no Cloudflare/WAF, `p95` based on one run each way, two-client rate limit untested).
  - Backlog & job-failure alerts (`alerts-backlog-failure` branch): Added `QueueBacklog` (`queue_length > 20`, `for: 2m`) and `HighJobFailureRate` (`> 15%` over `15m`, `for: 1m`) to `monitoring/alerts.yml` (16 rules validated via `promtool`), triggered both safely with synthetic users (`evidence/r09_alerts_backlog_and_failure_test.txt`), captured unmodified screenshots `evidence/23_queue_backlog_firing.png`, `evidence/24_high_job_failure_rate_firing.png`, and `evidence/25_grafana_dashboard_all_panels.png` (reading Grafana password from `.env` in-memory without printing it), and updated `evidence/README.md`, `docs/findings_register.md` (`H-16`), `docs/runbook.md`, `docs/release-gates.md`, and `README.md`.
  - Locally managed Cloudflare Tunnel (`cloudflare-tunnel` branch, squash-merged to `main`): Added `cloudflare/cloudflared:2026.2.0` under `--profile tunnel` on dedicated `cf_tunnel` network (`10.251.0.10`/`10.251.0.20`), internal Nginx `listen 8081` trusting `CF-Connecting-IP` only from `10.251.0.10` with identical security headers and deny rules, `docs/cloudflare.md`, initial 40-request burst (`evidence/r10_cloudflare_tunnel_burst.txt`: `24` `401`, `16` Nginx `429`), post-WAF retest (`evidence/r11_cloudflare_waf_retest.txt`: `20` `401`, `20` Cloudflare `429` `error code: 1015`; public `/certs/server.key` and `/nginx.conf` returned `404`; client IP masked as `<CLIENT_IP>`), and indexed sanitized Security Events export (`evidence/r12_cloudflare_security_events_sanitized.json`: `20` `ratelimit` blocks + `1` `firewallManaged` block on outside `POST /` flagged `CVE-2025-55182`; Bot Fight Mode enabled, effect untested). Credentials kept outside the repo in `../creditsafe-cloudflared`.
  - Final timeboxed items (`04:21`–`04:50 IST`): Idempotency `409` on prompt mismatch (`bd7bda9`, `evidence/t01_idempotency_409_test.txt`), strict `/api/auth/login` Nginx limit `1r/s burst=5` (`a778c32`, `evidence/t02_login_rate_limit_test.txt`), two-client rate-limit test on `creditsafe_anubis_edge` (`4104ac5`, `evidence/t03_two_client_anubis_rate_limit.txt`), approved GitHub `production` deploy dry-run (`53053205976`, `evidence/t04_deploy_approval_dryrun.txt`), `3×` before/after `k6` `p95` benchmark (`evidence/t05_k6_p95_3x_before_after.txt`, showing no clear HTTP improvement from pooling alone under 1 uvicorn worker), and `docs/test_report.md`.
  - Final polish (`final-polish` branch): Deleted merged remote branch `origin/hardening`; gated static demo bearer tokens behind `ENABLE_DEMO_TOKENS` (default `true` locally, verified `false` rejects static tokens with `401` while allowing `auth_sessions`, `evidence/t06_demo_token_flag_test.txt`); tested Cloudflare Free-plan Bot Fight Mode with 6 scripted HTTP requests (`evidence/t07_bot_fight_mode_test.txt`, none challenged, `cf-mitigated=None`, stopped `cloudflared` afterward); documented Production Secrets & KMS Migration Path in `docs/runbook.md`.
  - Multi-worker API & per-user rate limit (`multiworker-and-ratelimit` branch): Cleaned 6 merged local branches; added `PROMETHEUS_MULTIPROC_DIR=/tmp/prom_multiproc` + `multiprocess.MultiProcessCollector` in `app/api.py`, set `ConnectionPool(..., max_size=10)`, scaled `api` to `uvicorn --workers 4`, and added Redis-backed per-user `POST /api/generate` rate limit (`10/10s` per `user_id`). Verified monotonic `/metrics`, `[202×10, 429×4]` user rate limit, `test_auth.py` 7/7, `test_idempotency_conflict.py` 3/3, `canary_ok` (`evidence/t08_multiworker_and_user_rl_test.txt`), and `3×` `k6` `p95` benchmark (`evidence/t09_k6_p95_4workers_3x.txt`: warm `p95` `385ms–460ms`, `103–118 req/s`, cold run #1 `1.08s`).

## Verified by Evidence in This Repo

- `NoWorkers` `FIRING` & resolved: `evidence/10_noworkers_firing.png`, `evidence/11_noworkers_resolved.png`
- Chaos test (`kill worker`, `job_recovered` for both jobs, ledger reconciled): `evidence/test2_*.txt`
- Frontend check & CSP block on `http://localhost:8000/api`: `evidence/step2_check_frontend.txt`, `evidence/fix2_localhost_break_test.txt`, `evidence/14_canary_failing_localhost_config.png`
- Nginx dynamic DNS resolver (`401` after `api` recreate, not `502`): `evidence/fix1_nginx_resolver_test.txt`
- Secret scan (`gitleaks v8.21.2`, `main` exit `0`, throwaway `b16cbc2` blocked on CI): `evidence/step3_gitleaks_main.txt`, `evidence/step3_fake_secret_blocked.txt`, `evidence/18_ci_run_52844703725_fake_secret_blocked.png`
- `pip-audit 2.7.3 --strict` before (`7` CVEs) & after (`0` CVEs) + `smoke.py` 5/5 PASS: `evidence/step3_pip_audit.txt`, `evidence/step3_upgrade_fastapi_starlette.txt`, `evidence/step3_smoke_after_upgrade.txt`
- Trivy `v0.76.2` before (`api` PASS, `canary` FAIL) & all-green CI run (`52917833811`, `52920762191`, `52929396629`, `52930459604`): `evidence/17_*.png`–`20_*.png`
- k6 rate-limit before/after, scraping tests (unauth + auth, `0` leaks), `HighAuthFailureRate` firing: `evidence/step4_*.txt`, `evidence/15_high_auth_failure_rate_firing.png`
- 5 vs 20 workers 50-user drain comparison: `evidence/step4_20workers_comparison.md`
- PostgreSQL `api`-role RLS/RBAC test (5/5 PASS): `evidence/step5_db_security_test.txt`
- Logging-only `request_id` trace (`job_created` + `request` + worker logs): `evidence/step5_request_id_trace.txt`
- Live Grafana `11.3.1` dashboard with real Prometheus load-test data: `evidence/16_grafana_dashboard.png`
- Restyled `web/` UI screenshot (no token): `evidence/21_web_ui_restyled.png`
- Scripted & headless audit probes (`SEE` / `ACCESS` / `EXTRACT`): `evidence/task2_audit_probes.txt`
- Direct port `18000` closed (`F-18` fixed): `evidence/step7_f18_close_port_18000.txt`

## Not Yet Verified / Untested

- **Deploy approval workflow:** Verified via approved run `53053205976`, **dry-run only** (no cloud host attached).
- **Security Events screenshot:** Not captured; verification uses the sanitized JSON export `evidence/r12_cloudflare_security_events_sanitized.json`.
- **Cloudflare Bot Fight Mode on real headless browsers:** Tested against 6 simple scripted HTTP clients (`evidence/t07_bot_fight_mode_test.txt`, `cf-mitigated=None`); full browser-fingerprint challenges on Free tier remain unverified.

## Verified by me

*(Left blank intentionally for the author to fill in directly.)*
