# Incident Runbook, Setup, Deploy, Rollback & Release Gates

## 1. Alert Response Procedures

> **Reminder:** In Prometheus, `PENDING` (amber) is **not** `FIRING` (red). Confirm the alert has persisted past its `for:` window before declaring an active incident.

### `NoWorkers` (`workers_alive == 0`, `for: 1m`)
- **Verify it is not a false alarm:** Run `docker compose exec sweeper python -c "from app.common import db; db(); print('OK')"`. A sweeper-to-DB DNS failure previously caused a false red alert.
- **Check workers:** `docker compose ps worker` and `docker compose logs --tail 50 worker`.
- **Recover:** `docker compose up -d worker` (default `deploy.replicas: 20`). Confirm `workers_alive >= 1` and alert returns to `inactive`.

### `CreditsUnreconciled` (`credits_unreconciled > 0`, `for: 1m`)
- **Check whether it is a queue-drain delay vs a stuck/unrefunded job:**
  ```powershell
  docker compose exec -T db psql -U owner -d creditsafe -c "SELECT status, count(*) FROM jobs GROUP BY status;"
  ```
  *(Under 5 workers, 50 concurrent jobs crossed 10 min and briefly triggered `pending`; scaling to 20 workers eliminated this.)*
- **Inspect unreconciled rows:**
  ```powershell
  docker compose exec -T db psql -U owner -d creditsafe -c "SELECT id, user_id, status, attempts, created_at, updated_at FROM jobs WHERE status IN ('queued','running') AND created_at < now() - interval '10 minutes';"
  ```
- **Check sweeper logs:** `docker compose logs --tail 100 sweeper` (look for `job_recovered` or `sweep_error`).

### `ApiDown` (`up{job="api"} == 0`, `for: 1m`)
- Check `docker compose ps api` and `docker compose logs --tail 100 api`.
- Restart if needed: `docker compose up -d api`. Nginx uses `resolver 127.0.0.11 valid=10s;`, so it re-resolves `api` automatically.

### `HighErrorRate` (`5xx ratio > 0.05`, `for: 1m`)
- Check `docker compose logs --tail 100 api` for structured `{"event":"error", ...}` entries.
- Verify `db` and `redis` health via `docker compose ps`.

### `CanaryFailing` (`canary_last_success == 0`, `for: 1m`)
- Check `docker compose logs --tail 30 canary`.
  - `http=ERR` + `Failed to fetch`: suspect CSP block or bad `web/config.js` (e.g. `localhost` URL). Run `python scripts/check_frontend.py`.
  - `http=405` / `404`: check `web/config.js` (`apiBase` must be `"/api"`) and `web/nginx.conf`.
  - `http=502`: check `api` container health and Nginx resolver logs (`docker compose logs --tail 30 web`).
- Note: canary replays one fixed idempotency key (`canary-fixed-key-0001`), so it tests UI + Nginx + API accept path, **not** worker execution.

### `CanaryDown` (`up{job="canary"} == 0`, `for: 1m`)
- Check `docker compose ps canary` and `docker compose logs --tail 50 canary`.
- Restart: `docker compose up -d canary`.

### `DeepCanaryFailing` (`deep_canary_configured == 1 and deep_canary_last_success == 0`, `for: 1m`) & `DeepCanaryDown`
- Check `docker compose logs --tail 30 deep-canary` and `docker compose ps worker sweeper`.
- Note: deep canary creates a real job with a new `Idempotency-Key` every 10 minutes and polls until `succeeded` using its own dedicated test user (`DEEP_CANARY_TOKEN` in `.env`).

### `SweeperFailing` / `SweeperDown`
- `NoWorkers` is now guarded by `(time() - sweeper_last_success_timestamp_seconds) < 60`, so a broken sweeper triggers `SweeperFailing` or `SweeperDown` instead of a false `NoWorkers`.
- Check `docker compose logs --tail 50 sweeper` and verify DB connectivity: `docker compose exec sweeper python -c "from app.common import db; db(); print('OK')"`.

### `UnexpectedAdminAccessDenied` & `AdminEndpointUsed` (`for: 0m`)
- Inspect `docker compose logs --tail 50 api | Select-String "admin_access"`.
- Confirm whether access to `GET /api/admin/summary` was authorized.

### Alertmanager & Optional Discord Notification
- Alertmanager (`http://127.0.0.1:9093`) routes all alerts to `alert-logger` (`http://alert-logger:8088/alerts`).
- If `DISCORD_WEBHOOK_URL` is unset in `.env`, alerts are logged to stdout only and **no person is notified**.
- Never commit or log `DISCORD_WEBHOOK_URL`.

### `QueueBacklog` (`queue_length > 20`, `for: 2m`)
- Check `docker compose ps worker` (expected `20` running replicas) and `docker compose logs --tail 50 worker`.
- Inspect queued vs running jobs: `docker compose exec -T db psql -U owner -d creditsafe -c "SELECT status, count(*) FROM jobs GROUP BY status;"`.
- If a single user is flooding, note the per-user cap is `3` active jobs; if legitimate traffic increased, scale workers.

### `HighJobFailureRate` (`> 15%` of finished jobs over `15m`, `for: 1m`)
- Check `docker compose logs --tail 100 worker | Select-String "job_failed|job_retry"`.
- Confirm whether failures are synthetic (`prompt` starting with `fail`) or a real upstream/DB issue.
- Alert resolves automatically once the 15-minute failure percentage drops below `15%`.

### `HighAuthFailureRate` (`401 > 5/s`, `for: 30s`) & `HighNotFoundRate` (`404 > 5/s`, `for: 30s`)
- Inspect `docker compose logs --tail 100 web` for abusive client IPs or scraping patterns.
- Confirm Nginx rate limiting (`10r/s`, `burst=20 nodelay`, HTTP `429`) is active: `docker compose exec -T web nginx -t`.
- Reminder: Cloudflare WAF rate limiting protects `https://creditsafe.dpdns.org` when `cloudflared` (`--profile tunnel`) is running; local dev ports `18080`/`18443` rely on Nginx per-IP limits (`api_limit 10r/s burst=20`, `login_limit 1r/s burst=5`).

---

## 2. Setup, Deploy & Rollback

### Local Setup
1. Copy `.env.example` to `.env` and fill in unique alphanumeric values (including `GRAFANA_ADMIN_PASSWORD`).
2. Start the stack: `docker compose up --build -d`
3. Verify: `docker compose ps`, `python scripts/check_frontend.py`, `python tests/test_db_security.py`.
4. Run smoke test (takes several minutes): `docker compose exec -T api python -u tests/smoke.py`.

### Standard Deploy Steps
1. Ensure all release gates (Section 3) pass on the commit to deploy.
2. Pull the commit and rebuild affected services: `docker compose up --build -d`.
3. Confirm `docker compose ps` shows healthy services and `docker compose logs --tail 20 canary` prints `canary_ok`.
4. Confirm `http://localhost:9090/alerts` shows all 16 rules `inactive`.

### Rollback Steps
1. Identify the last known-good commit: `git log --oneline -n 10`.
2. Check out the target commit (or `git revert <bad-commit>` on `main` — avoid force-pushing).
3. Rebuild and restart: `docker compose up --build -d`.
4. Re-verify `python scripts/check_frontend.py`, `curl -i http://127.0.0.1:18080/api/credits` (expect `401`, not `502`), `canary_ok`, and Prometheus alerts green.

---

## 3. Release Gates

All gates must pass before promoting a change to production (no manual Friday deploys):

1. `frontend-check`: `python scripts/check_frontend.py` exits `0` (no `localhost`/`127.0.0.1`, no unsafe DOM sinks, `apiBase` present).
2. `secret-scan`: `gitleaks v8.21.2` (`--config /repo/.gitleaks.toml --log-opts="HEAD" --redact --exit-code 1`) exits `0`.
3. `dependency-scan`: `pip-audit==2.7.3 --strict` exits `0` for `requirements.txt` and `canary/requirements.txt`.
4. `image-scan`: Trivy (`v0.76.2`, `HIGH,CRITICAL`, `ignore-unfixed: true`) exits `0` on `api` and `canary` images. *(Verified green on GH Actions `main` runs, e.g. `53039307797`.)*
5. `db-security`: `python tests/test_db_security.py` exits `0` (5/5 RLS/RBAC invariants).
6. `smoke`: `tests/smoke.py` exits `0` (5/5 functional + idempotency + refund checks).
7. `canary`: `canary_ok` (`http=202`) logged and `CanaryFailing` `inactive`.

---

## 4. Production Secrets & KMS Migration Path

This local assignment stack stores runtime credentials in a gitignored `.env` file (`gitleaks` blocks commits). That is acceptable for a single developer laptop, **not** for production. A local HashiCorp Vault container with a plaintext unseal token was intentionally avoided because it would add complexity without solving "secret zero."

When moving to production:
1. **Replace `.env` with a managed secret store:**
   - **Docker Swarm / single-node hardening:** Docker Secrets mounted at `/run/secrets/*` (read-only tmpfs, not visible in `docker inspect` env).
   - **Kubernetes / multi-host:** HashiCorp Vault (auto-unseal via cloud KMS + Vault Agent Injector) or AWS Secrets Manager / GCP Secret Manager with short-lived IAM workload identity (no static bootstrap keys).
2. **Disable static demo tokens:** Set `ENABLE_DEMO_TOKENS=false` in production so only `auth_sessions` issued by `/api/auth/login` (`argon2id`) are accepted.
3. **Rotation cadence:**
   - Database role passwords (`APP_DB_PASSWORD`, `WORKER_DB_PASSWORD`) and `REDIS_PASSWORD`: rotate every 90 days (or immediately on suspected exposure).
   - `DISCORD_WEBHOOK_URL` and `GRAFANA_ADMIN_PASSWORD`: rotate every 90–180 days.
   - `cloudflared` tunnel credentials JSON: rotate annually or when regenerating the tunnel.
4. **TLS certificates:** Replace the self-signed local certificate with Let's Encrypt / ACME or terminate TLS at the managed edge (Cloudflare/ALB).
5. **Auditability:** Enable secret-access audit logs in the KMS/secret store and alert on unexpected reads or failed rotations.
