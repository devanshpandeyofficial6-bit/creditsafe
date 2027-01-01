# CreditSafe Studio

Safe for your credits. No video, no charge. Your credits are spent only on success.

CreditSafe is a working name for this assignment, not affiliated with the company Creditsafe.

## Assignment Deliverables Map (Tasks 1–7)

| Task / Deliverable | Status | Primary File(s) & Evidence |
| --- | --- | --- |
| **1. Credit-safe API, Worker, RLS, Idempotency & Sweeper** | **PASS** | `app/`, `db/init.sh`, `db/migrations/`, `tests/smoke.py`, `tests/test_db_security.py`, `tests/test_idempotency_conflict.py`, `evidence/step5_db_security_test.txt`, `evidence/t01_idempotency_409_test.txt`, `evidence/test2_*.txt` |
| **2. Frontend (`web/`), CSP, Check Script & Canaries** | **PASS** | `web/`, `scripts/check_frontend.py`, `canary/canary.py`, `canary/deep_canary.py`, `evidence/21_web_ui_restyled.png`, `evidence/14_canary_failing_localhost_config.png`, `evidence/h11_deep_canary.txt` |
| **3. CI Security Gates (SHA-pinned, Secret/Dep/Image Scans)** | **PASS** | `.github/workflows/ci.yml`, `.gitleaks.toml`, `docs/release-gates.md`, `evidence/18_ci_run_52844703725_fake_secret_blocked.png`, `evidence/20_ci_run_52917833811_all_green.png` |
| **4. Load Testing, Rate Limits, Abuse Alerts & Edge WAF** | **PASS** *(Bot Fight Mode untested)* | `loadtest/`, `web/nginx.conf`, `monitoring/anubis/`, `docs/cloudflare.md`, `docs/test_report.md`, `evidence/step4_*.txt`, `evidence/t02_*.txt`, `evidence/t03_*.txt`, `evidence/r10`–`r12` |
| **5. Monitoring, Alerts, Alertmanager (Discord) & Grafana** | **PASS** | `monitoring/alerts.yml` (16 rules), `monitoring/alertmanager.yml`, `alert-logger/`, `monitoring/grafana/`, `evidence/10_*.png`, `evidence/23_*.png`, `evidence/24_*.png`, `evidence/25_grafana_dashboard_all_panels.png`, `evidence/h22_*.txt` |
| **6. Incident Postmortem, Runbook, Architecture & Findings** | **PASS** | `docs/postmortem.md`, `docs/runbook.md`, `docs/architecture.md`, `docs/findings_register.md`, `docs/agent_audit.md`, `evidence/r01_refund_sql_test.txt`, `evidence/h09_rollback_drill.txt` |
| **7. Hardening, Login/Sessions, Redis Auth & Deploy Approval** | **PASS** *(`deploy.yml` dry-run only)* | `db/migrations/001..003`, `app/common.py`, `.github/workflows/deploy.yml`, `evidence/h01`, `h04`, `h05`, `h08`, `h12`, `h19`, `h21`, `t04_deploy_approval_dryrun.txt` |

Local credit-backed async job submission stack with Nginx reverse proxy, FastAPI API, RQ workers (`replicas: 20`), PostgreSQL (with Row-Level Security), Redis, sweeper reconciler, Playwright synthetic canary, Prometheus alerts, and provisioned Grafana dashboard.

## Quickstart (Fresh Clone)

```bash
# 1. Create .env from template (fill in unique alphanumeric values, including GRAFANA_ADMIN_PASSWORD)
cp .env.example .env

# 2. Generate the gitignored self-signed local TLS cert (Linux / macOS / Git Bash):
bash scripts/generate_tls_cert.sh

# 3. Start the stack (fresh DB volumes run db/init.sh + db/migrations/001..003 automatically)
docker compose up --build -d
docker compose ps
```

**Windows PowerShell (TLS certificate generation & startup):**
```powershell
Copy-Item .env.example .env   # fill in your own values (never commit .env)
New-Item -ItemType Directory -Force -Path web\certs | Out-Null
docker run --rm -v "${PWD}\web\certs:/certs" alpine:3.20 sh -c "apk add --no-cache openssl >/dev/null && openssl req -x509 -nodes -newkey rsa:2048 -keyout /certs/server.key -out /certs/server.crt -days 30 -subj '/CN=creditsafe-local' >/dev/null 2>&1"
docker compose up --build -d
docker compose ps
```

**Upgrading an existing database volume** (does not delete data):
```powershell
foreach ($m in @("001_harden_users.sql","002_user_roles.sql","003_auth_sessions.sql")) {
  Get-Content "db\migrations\$m" -Raw | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U owner -d creditsafe
}
```

**Optional `.env` keys:** `DEEP_CANARY_TOKEN` (enables scheduled 10m deep canary; generate a dedicated user with `python scripts/seed_deep_canary.py`), `DISCORD_WEBHOOK_URL` (enables Discord forwarding in `alert-logger`; never logged). `REDIS_PASSWORD` is **required** in `.env` (enforced via `--requirepass` on Redis and used by `api`, `worker`, and `sweeper`).

- **Public Cloudflare Tunnel (optional `--profile tunnel`):** `https://creditsafe.dpdns.org` (locally managed `cloudflared` `2026.2.0` → internal `http://web:8081`; credentials stored outside repo in `../creditsafe-cloudflared`).
- **Web UI & API proxy (HTTP, localhost only):** http://127.0.0.1:18080 (`api` is internal-only; direct host port `18000` removed to close `F-18`)
- **Web UI & API proxy (HTTPS, self-signed local cert):** https://127.0.0.1:18443 (`web/certs/` is gitignored)
- **Anubis PoW Bot-Challenge Proxy (`v1.25.0`, localhost only):** http://127.0.0.1:18088 (no User-Agent bypass; canaries call internal `http://web:80` directly)
- **Prometheus Alerts:** http://127.0.0.1:9090/alerts
- **Alertmanager:** http://127.0.0.1:9093 (forwards to `alert-logger`, optional Discord webhook from `.env`)
- **Grafana Dashboard:** http://127.0.0.1:3000 (`admin` / `GRAFANA_ADMIN_PASSWORD` from `.env`)
- **Logs:** `docker compose logs -f api worker sweeper canary deep-canary web anubis alert-logger`

## Checks & Tests

```powershell
python scripts/check_frontend.py                 # fails on localhost/127.0.0.1 or unsafe DOM sinks
python tests/test_db_security.py                 # 5/5 PostgreSQL api-role RLS/RBAC checks (rolled back)
python tests/test_auth.py                        # argon2 login, expiring sessions, logout, lockout, DB privileges
python tests/test_prompt_isolation.py            # verifies worker internal prompt never leaks to web/API/logs
docker compose exec -T api python -u tests/smoke.py  # full end-to-end smoke test (takes a few minutes)
python scripts/scrape_test.py                    # self-targeted unauthenticated scraping test (expects 429)
```

## Credit Rules

`reserve (-1)` when the job is created, then exactly one of `settle (0)` or `release (+1)` enforced by PostgreSQL `UNIQUE(job_id, kind)` and the `one_outcome` partial unique index.

## Chaos & Alert Tests

- **Alert test:** `docker compose stop worker` triggers `NoWorkers` (`FIRING` after `for: 1m`). `docker compose start worker` resolves it.
- **Chaos test:** During `tests/smoke.py`, `docker compose kill worker` → wait 30s → `docker compose up -d worker`. Sweeper emits `job_recovered` after ~150s and reconciles all jobs (`evidence/test2_sweeper_worker_logs.txt`).

## Reset

`docker compose down -v` deletes all database and Grafana volumes. Needed after changing `db/init.sh` or `.env` passwords.

## Documentation

- [Findings Register](docs/findings_register.md)
- [Blameless Postmortem & Refund Plan](docs/postmortem.md)
- [Incident Runbook, Deploy, Rollback & Release Gates](docs/runbook.md)
- [Architecture, Trust Boundaries, Attack Surface & Risk Heatmap](docs/architecture.md)
- [Client-Facing Audit](docs/agent_audit.md)
- [Test Report (Load & Security)](docs/test_report.md)
- [Evidence Index](evidence/README.md)
- [AI Usage Log](AI_USAGE.md)

## Known Limitations

- **Edge / WAF / DDoS protection:** A locally managed **Cloudflare Tunnel** (`creditsafe.dpdns.org`, `--profile tunnel`) is configured and tested (`evidence/r10_cloudflare_tunnel_burst.txt`, `evidence/r11_cloudflare_waf_retest.txt`, `evidence/r12_cloudflare_security_events_sanitized.json`). Cloudflare's `/api/` rate-limiting rule is **verified** (`20` requests blocked in Security Events, HTTP `429` `error code: 1015`). Cloudflare managed rules also blocked `1` outside `POST /` flagged as `CVE-2025-55182` (does not imply the app was vulnerable or confirm an attack). Free-plan **Bot Fight Mode** did not challenge 6 simple scripted HTTP requests (`evidence/t07_bot_fight_mode_test.txt`); adding a **Custom WAF rule** (`Managed Challenge` on empty/`curl/`/`python-requests`/`headlesschrome`/`wget/` UAs) challenged all 5 matching requests (`HTTP 403`, `cf-mitigated=challenge`) while allowing a normal Chrome UA (`200`) (`evidence/t10_cloudflare_custom_waf_bot_rule_test.txt`). *(Spoofed browser UAs still require JS/TLS fingerprinting.)* An **Anubis `v1.25.0`** proof-of-work proxy is available on `127.0.0.1:18088` (no UA bypass). Direct host ports `18080`/`18443` remain published for local dev. Two-client rate-limit separation on `creditsafe_anubis_edge` is recorded in `evidence/t03_two_client_anubis_rate_limit.txt`.
- **Shallow + Deep Canary coverage:** the shallow Playwright canary replays one fixed idempotency key every 60s (UI + Nginx + API accept). A separate **deep canary** (`canary/deep_canary.py`, every 600s) submits a real job with a new key through to `succeeded` using its own dedicated user (`DEEP_CANARY_TOKEN` in `.env` — inactive until configured in `.env`).
- **API accept latency (`p95`):** Upgraded to **`uvicorn --workers 4`** with **`PROMETHEUS_MULTIPROC_DIR=/tmp/prom_multiproc`** + `multiprocess.MultiProcessCollector` (`ConnectionPool max_size=10`). Verified monotonic `/metrics` across 5 scrapes (`evidence/t08_multiworker_and_user_rl_test.txt`). On `3×` `k6` `50`-user `POST /api/generate` runs (`evidence/t09_k6_p95_4workers_3x.txt`), cold-pool run #1 was `p95=1.08s` (`44.6 req/s`), while warm runs #2–#3 dropped to **`p95=460.48ms` (`102.6 req/s`)** and **`385.3ms` (`118.3 req/s`)** — vs `~1.03s` (`49.3 req/s`) on `1` worker (`evidence/t05_k6_p95_3x_before_after.txt`).
- **Login rate limit & lockout:** `/api/auth/login` has a stricter per-IP Nginx limit (`1r/s`, `burst=5 nodelay`, `429`) on both main and tunnel server blocks (`evidence/t02_login_rate_limit_test.txt`), reducing deliberate single-IP lockout but **not eliminating** distributed-IP lockout.
- **Redis AUTH password:** enabled (`REDIS_PASSWORD` required in `.env`; unauthenticated `PING` returns `NOAUTH Authentication required.`). Still no KMS/Vault secret rotation.
- **Alert notification:** Alertmanager (`:9093`) forwards to `alert-logger`, which optionally forwards to `DISCORD_WEBHOOK_URL` from `.env` (never logged). When unset, **no person is notified**.
- **Deployment approval workflow:** `.github/workflows/deploy.yml` uses GitHub Environment `production` and was verified via an approved run (`53053205976`, `evidence/t04_deploy_approval_dryrun.txt`), labelled **dry-run only** (no cloud host attached).
- **Public repository note:** fictional proprietary worker prompt template in `app/worker.py` is a placeholder only; real proprietary prompts must never be committed to a public repo.
- **Additional known limitations:**
  - **Demo tokens:** static `DEMO_TOKEN_A`/`DEMO_TOKEN_B` are now gated behind `ENABLE_DEMO_TOKENS` (defaults to `true` for local demo UI and smoke tests; set `ENABLE_DEMO_TOKENS=false` in production to reject static bearer tokens and require `argon2id` `auth_sessions` from `/api/auth/login`). Verified both modes in `evidence/t06_demo_token_flag_test.txt`.
  - **Single host:** all services run on one local Docker Desktop host (no multi-AZ failover or managed DB/Redis).
  - **`.env` secrets:** secrets are stored in a local gitignored `.env` file with no KMS/Vault or automated rotation. See [Production Secrets & KMS Migration Path](docs/runbook.md#4-production-secrets--kms-migration-path) for the production rollout plan.
  - **Slow or distributed abuse:** per-IP Nginx/Cloudflare limits plus the Redis per-user `POST /api/generate` rate limit (`10/10s` per `user_id`, `evidence/t08_multiworker_and_user_rl_test.txt`) block single-IP floods and single-account multi-IP floods, but do not fully stop slow-rate abuse distributed across *many* accounts and IPs.
  - **Unknown deduction mechanism (fictional incident):** the postmortem brief does not establish how credits were deducted when requests targeted `http://localhost:8000/api`; orphaned deductions (`job_id IS NULL`) require separate reconciliation (`docs/postmortem.md`).
