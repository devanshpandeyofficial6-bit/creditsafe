# Postmortem — Friday Frontend Deploy Outage (Fictional Incident)

> **Incident Type:** Complete `Generate` outage with unrefunded credit deductions (fictional assignment scenario)  
> **Severity:** SEV-1 (total core feature outage + customer billing impact)  
> **Status:** Mitigated (rollback completed); remediation controls implemented in local repo  
> **Date / Timezone:** Friday (fictional), all times **IST (UTC+05:30)**  
> **Duration:** `10:05` → `14:10` IST (**4 hours 5 minutes**)  
> **Customer Impact:** `312` failed `Generate` requests with credits deducted and **not refunded**  

---

## 1. Executive Summary

At **10:05 IST** on Friday, a manual frontend deployment replaced the live frontend configuration with a build calling `http://localhost:8000/api` instead of the relative Nginx-proxied path `/api`. Sign-ups continued to work, but starting at **10:20 IST**, every user-initiated `Generate` request failed in the browser (blocked by CSP / unreachable `localhost:8000`), while **312** credit deductions occurred without automatic refunds.

Detection relied entirely on a customer WhatsApp complaint at **12:40 IST** (2 hours 20 minutes after failure began). Root cause was identified at **13:30 IST** and resolved by rolling back to the previous frontend version at **14:10 IST**. No automated frontend config check, synthetic canary, or billing reconciliation alert prevented or caught the outage.

---

## 2. Timeline (IST)

| Time (IST) | Event |
| --- | --- |
| **10:05** | Manual Friday frontend deploy pushed without CI frontend validation or canary gating. |
| **10:20** | Sign-ups continue working; every `Generate` action begins failing in end-user browsers while credits continue to be deducted. |
| **12:40** | **Detection:** First customer complaint arrives via WhatsApp (**2h 20m** after impact began). |
| **13:30** | Root cause identified: deployed frontend is calling `http://localhost:8000/api` instead of `/api`. |
| **14:10** | Previous frontend version restored; service recovers (**4h 05m** total duration). `312` failed requests confirmed unrefunded. |

---

## 3. Root Cause & Contributing Factors

### Primary Cause
- A hardcoded development URL (`http://localhost:8000/api`) reached the deployed frontend configuration. In production/local Nginx-proxied environments, browsers cannot reach the backend at `http://localhost:8000/api` (and strict CSP `connect-src 'self'` blocks cross-origin calls — directly reproduced in `evidence/fix2_localhost_break_test.txt`).

### Contributing Factors (Blameless System Analysis)
1. **Manual deployment without automated gates:** Nothing blocked `localhost` or `127.0.0.1` from shipping in `web/`.
2. **No synthetic canary:** Zero automated checks clicked `Generate` through the real browser UI after deployment. Detection took **2h 20m** via WhatsApp.
3. **No billing/reconciliation alerting:** Unrefunded deductions accumulated silently (`312` jobs) without triggering a `CreditsUnreconciled` page.
4. **Friday manual release window:** No rollback automation or pre-approved release checklist was enforced.
5. **Credit-reservation decoupling gap (fictional scenario note):** In the fictional incident, failed requests deducted credits without refunding them. *(Note: in this repository's actual backend, `db/init.sh` enforces `one_outcome` unique index and `app/worker.py` settles/releases exactly once; `tests/smoke.py` and `evidence/test2_ledger.txt` prove failed jobs refund `+1` automatically.)*

---

## 4. What Went Well / What Went Poorly

### What Went Well
- Rollback cleanly restored service within 40 minutes of root-cause identification (`13:30` → `14:10 IST`).
- Sign-up flow remained unaffected during the incident.
- The actual `creditsafe` repo ledger is append-only and enforces `UNIQUE(job_id, kind)` + `one_outcome`, making audit and idempotent refund calculations straightforward.

### What Went Poorly
- **Mean Time to Detect (MTTD):** `2h 20m` (customer WhatsApp report instead of automated monitoring).
- **Mean Time to Resolve (MTTR):** `3h 50m` from failure start (`10:20` → `14:10`).
- **Billing integrity:** `312` failed attempts deducted credits with no refund triggered automatically.
- **No release guardrails:** Manual deploy bypassed static checks, staging verification, and canary validation.

---

## 5. Credit Refund Plan (312 Failed Requests)

All refunds must be **append-only** (never `UPDATE` or `DELETE` `ledger` rows), **idempotent**, **auditable**, and executed inside a verified transaction by the `owner` (or privileged reconciliation) role — never by the `api` role (proven blocked in `evidence/step5_db_security_test.txt`).

### Step 1 — Freeze Scope & Identify Affected Jobs (Read-Only)
1. Query all jobs created during the incident window (`10:05`–`14:10 IST` on the incident date) with `status = 'failed'` (or stuck non-succeeded) that have a `reserve` (`-1`) row and **no** `release` (`+1`) row:
   ```sql
   SELECT j.id AS job_id, j.user_id, j.created_at, j.status
   FROM jobs j
   WHERE j.created_at >= '<INCIDENT_DATE> 10:05:00+05:30'
     AND j.created_at <= '<INCIDENT_DATE> 14:10:00+05:30'
     AND j.status = 'failed'
     AND EXISTS (
       SELECT 1 FROM ledger l WHERE l.job_id = j.id AND l.kind = 'reserve' AND l.amount = -1
     )
     AND NOT EXISTS (
       SELECT 1 FROM ledger l WHERE l.job_id = j.id AND l.kind = 'release'
     )
   ORDER BY j.created_at;
   ```
2. Verify row count equals **`312`** (export CSV/list of `job_id` and `user_id` to an internal ticket, never to public Git).

### Step 2 — Dry Run in a Rolled-Back Transaction
Execute the exact refund `INSERT` wrapped in `BEGIN; ... ROLLBACK;` first, confirming:
- Exactly `312` rows would be inserted.
- Zero conflicts on `UNIQUE(job_id, kind)` and `one_outcome`.
- Every affected `user_id` balance increases by exactly the number of their affected jobs.

### Step 3 — Execute Idempotent Refund (Production)
```sql
BEGIN;
INSERT INTO ledger (user_id, job_id, kind, amount)
SELECT j.user_id, j.id, 'release', 1
FROM jobs j
WHERE j.created_at >= '<INCIDENT_DATE> 10:05:00+05:30'
  AND j.created_at <= '<INCIDENT_DATE> 14:10:00+05:30'
  AND j.status = 'failed'
  AND EXISTS (
    SELECT 1 FROM ledger l WHERE l.job_id = j.id AND l.kind = 'reserve' AND l.amount = -1
  )
  AND NOT EXISTS (
    SELECT 1 FROM ledger l WHERE l.job_id = j.id AND l.kind IN ('settle', 'release')
  )
ON CONFLICT (job_id) WHERE kind IN ('settle', 'release') DO NOTHING;
COMMIT;
```

### Step 4 — Verify & Communicate
1. Re-run the Step 1 read-only query → confirm **`0` rows** remain.
2. Confirm Prometheus `credits_unreconciled == 0` and `CreditsUnreconciled` is `inactive`.
3. Re-run the Step 3 SQL safely once more in a dry run to prove **idempotency** (`0` new rows).
4. Notify affected users that their deducted credits have been refunded automatically (1 credit per failed job during the `10:20–14:10 IST` window).

---

## 6. Preventive Action Items (Implemented vs Open)

| Action Item | Status in Repo | Evidence |
| --- | --- | --- |
| Block `localhost` / `127.0.0.1` and unsafe DOM sinks in `web/` | **Implemented & verified** | `scripts/check_frontend.py`, `evidence/fix2_localhost_break_test.txt` |
| Move API base URL into `web/config.js` (`/api`) behind Nginx proxy | **Implemented & verified** | `web/config.js`, `web/nginx.conf`, `evidence/fix1_nginx_resolver_test.txt` |
| Synthetic Playwright canary clicking `Generate` every 60s + `CanaryFailing` alert | **Implemented & verified** | `canary/canary.py`, `evidence/13_canary_failing_broken_config.png`, `evidence/14_canary_failing_localhost_config.png` (`102.4s` MTTD vs `2h 20m`) |
| `CreditsUnreconciled` Prometheus alert | **Implemented & observed pending under 5-worker load** | `monitoring/alerts.yml`, `evidence/step4_50users_generate_and_drain.txt` |
| CI pipeline with pinned actions (`frontend-check`, `gitleaks`, `pip-audit`, `trivy`) | **Implemented; remote run queued** | `.github/workflows/ci.yml`, `evidence/step3_gitleaks_main.txt`, `evidence/step3_upgrade_fastapi_starlette.txt` |
| Release freeze / no manual Friday deploys without green CI + rollback plan | **Documented** | `docs/runbook.md` (Release Gates) |
| Extend canary to test full queue/worker completion (not only single replayed idempotency key) | **Open** | `README.md` Known limitations |
| Configure external alert routing (PagerDuty/Slack/Email via Alertmanager) | **Open / Untested** | No Alertmanager service configured yet |
