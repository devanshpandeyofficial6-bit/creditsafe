# CreditSafe Studio

Safe for your credits. No video, no charge. Your credits are spent only on success.

CreditSafe is a working name for this assignment, not affiliated with the company Creditsafe.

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
- [Evidence Index](evidence/README.md)
- [AI Usage Log](AI_USAGE.md)

## Known Limitations

- **Edge / WAF / DDoS protection:** A locally managed **Cloudflare Tunnel** (`creditsafe.dpdns.org`, `--profile tunnel`) is configured and tested (`evidence/r10_cloudflare_tunnel_burst.txt`, `evidence/r11_cloudflare_waf_retest.txt`, `evidence/r12_cloudflare_security_events_sanitized.json`). Cloudflare's `/api/` rate-limiting rule is **verified** (`20` requests blocked in Security Events, HTTP `429` `error code: 1015`). Cloudflare managed rules also blocked `1` outside `POST /` flagged as `CVE-2025-55182` (does not imply the app was vulnerable or confirm an attack). **Bot Fight Mode** is enabled, **effect untested**. An **Anubis `v1.25.0`** proof-of-work proxy is available on `127.0.0.1:18088` (no UA bypass). Direct host ports `18080`/`18443` remain published for local dev. **Two-client rate limit behind Anubis is untested** (Docker Desktop NAT collapses localhost clients to one gateway IP).
- **Shallow + Deep Canary coverage:** the shallow Playwright canary replays one fixed idempotency key every 60s (UI + Nginx + API accept). A separate **deep canary** (`canary/deep_canary.py`, every 600s) submits a real job with a new key through to `succeeded` using its own dedicated user (`DEEP_CANARY_TOKEN` in `.env` — inactive until configured in `.env`).
- **API accept latency (`p95`):** original `p95` was `2.01s` (5 workers) / `2.05s` (20 workers) in `step4_50users_*.txt`. Controlled `k6` `POST /api/generate` rerun (`evidence/r02_k6_p95_before_after_pool.txt`, **based on one run each way**, 50 fresh users, empty queue, 1 uvicorn worker) measured **`p95 = 1.33s` (`37.15 req/s`)** without pooling vs **`p95 = 788.31ms` (`62.61 req/s`, `-40.7%`)** with `psycopg-pool==3.3.4`. *(Earlier `evidence/h10_generate_p95_investigation.txt` measured DB calls only, not HTTP `k6` latency.)* Keeping **1 uvicorn worker** so Prometheus metrics stay accurate.
- **Redis AUTH password:** enabled (`REDIS_PASSWORD` required in `.env`; unauthenticated `PING` returns `NOAUTH Authentication required.`). Still no KMS/Vault secret rotation.
- **Alert notification:** Alertmanager (`:9093`) forwards to `alert-logger`, which optionally forwards to `DISCORD_WEBHOOK_URL` from `.env` (never logged). When unset, **no person is notified**.
- **Deployment approval workflow:** `.github/workflows/deploy.yml` uses GitHub Environment `production` (dry-run only). **Unverified** until the environment and Required reviewers are configured and a real run is approved.
- **Public repository note:** fictional proprietary worker prompt template in `app/worker.py` is a placeholder only; real proprietary prompts must never be committed to a public repo.
