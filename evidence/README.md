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

## Command Outputs

| File | Description |
| --- | --- |
| `step1_compose_ps.txt` | Output of `docker compose ps` captured after organizing Step 1 evidence. |
| `step1_git_diff_stat.txt` | Note: repo was initialized in Step 1 (no prior git history). |

## Not Yet Captured / Untested

- `NoWorkers` alert actually transitioning to **`FIRING` (red)** (workers were restarted before the 1-minute `for:` window completed).
- Chaos test (`docker compose kill worker` while a job is running, wait 30s, restart worker, verify sweeper recovery after ~150s and final ledger balance).
- Web frontend (`web/`), `scripts/check_frontend.py`, Playwright canary and broken `config.js` alert timing (Step 2).
- CI scans and blocked fake-secret PR/branch proof (Step 3).
- k6 50-user baseline, Nginx rate limits + abuse alerts, post-limit k6 run, and scraping test (Step 4).
- Documentation set under `docs/` (Step 5).
