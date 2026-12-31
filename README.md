# CreditSafe Studio

Safe for your credits. No video, no charge. Your credits are spent only on success.

CreditSafe is a working name for this assignment, not affiliated with the company Creditsafe.

Local credit-backed async job submission stack with Nginx reverse proxy, FastAPI API, RQ workers (`replicas: 20`), PostgreSQL (with Row-Level Security), Redis, sweeper reconciler, Playwright synthetic canary, Prometheus alerts, and provisioned Grafana dashboard.

## Quickstart

```powershell
cp .env.example .env      # fill in your own values including GRAFANA_ADMIN_PASSWORD
docker compose up --build -d
docker compose ps
```

- **Web UI & API proxy (via Nginx, localhost only):** http://127.0.0.1:18080 (`api` is internal-only; direct host port `18000` removed to close `F-18`)
- **Prometheus Alerts:** http://127.0.0.1:9090/alerts
- **Grafana Dashboard:** http://127.0.0.1:3000 (`admin` / `GRAFANA_ADMIN_PASSWORD` from `.env`)
- **Logs:** `docker compose logs -f api worker sweeper canary web`

## Checks & Tests

```powershell
python scripts/check_frontend.py                 # fails on localhost/127.0.0.1 or unsafe DOM sinks
python tests/test_db_security.py                 # 5/5 PostgreSQL api-role RLS/RBAC checks (rolled back)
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

- **No Cloudflare / WAF / bot challenge:** there is no WAF, bot challenge, or CDN in front of the app. Rate limiting is enforced only per-IP inside Nginx (`10r/s`, `burst=20 nodelay`, HTTP `429`). Shared NAT IPs share one bucket. Direct host port `18000` has been removed (`F-18` fixed), so `api` is reachable only over the internal Docker network via Nginx and Prometheus.
- **Canary coverage:** the Playwright canary replays one fixed idempotency key (`canary-fixed-key-0001`), so it tests the page, Nginx proxy, and `POST /api/generate` accept response — **not** queue or worker processing.
- **API accept latency (`p95 ≈ 2.0s`):** under 50 concurrent `POST /api/generate` requests, API `p95` was `2.01s` (5 workers) and `2.05s` (20 workers) just to accept a job (`HTTP 202`). Scaling workers fixed queue drain (`667.5s → 197.3s`), **not** API accept latency. Open limitation (not yet investigated).
- **Demo tokens:** static bearer tokens stand in for a real identity provider / login flow.
- **No Alertmanager:** Prometheus evaluates alerts locally on `:9090`, but no external paging destination (Slack/Email/PagerDuty) is wired yet.
- **Untested items:** remote GitHub Actions runs (currently `queued` during active `githubstatus.com` runner incident, including Trivy image scan output).
