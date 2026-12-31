# Postmortem — Friday Frontend Deploy Outage (Fictional Incident)

> **Incident Type:** Complete `Generate` outage with unrefunded credit deductions (fictional assignment scenario)  
> **Severity:** SEV-1 (total core feature outage + customer billing impact)  
> **Status:** Mitigated (rollback completed); preventive controls documented below  
> **Date / Timezone:** Friday (fictional), all times **IST (UTC+05:30)**  
> **Duration:** `10:05` → `14:10` IST (**4 hours 5 minutes**)  
> **Customer Impact:** `312` failed `Generate` requests with credits deducted and **not refunded**  

---

## 1. Executive Summary

At **10:05 IST** on Friday, a manual frontend deployment shipped a build calling `http://localhost:8000/api` instead of the server-proxied API path `/api`. Sign-ups continued to work, but starting at **10:20 IST**, every `Generate` request failed while credits continued to be deducted and were not refunded.

**How credits were deducted during the outage is currently unknown** — requests sent to `http://localhost:8000/api` from end-user browsers may never have reached the server at all. *(Assumption: deduction could have occurred via a separate pre-generation call, a client-side optimistic/stale backend path, or an unrelated synchronous step outside the failing endpoint; this must be confirmed from backend and payment/ledger audit logs before finalizing refunds.)*

Detection relied solely on a customer WhatsApp complaint at **12:40 IST** (2 hours 20 minutes after failures began). The misconfigured API base URL was identified at **13:30 IST** and rolled back at **14:10 IST**. `312` failed attempts remained unrefunded.

---

## 2. Timeline (IST)

| Time (IST) | Event |
| --- | --- |
| **10:05** | Manual Friday frontend deployment executed without automated frontend checks or canary gating. |
| **10:20** | Sign-ups continue working; every `Generate` request fails while credits are deducted and not refunded. *(Mechanism of deduction is unknown — requests to `http://localhost:8000/api` may never have reached the backend.)* |
| **12:40** | **Detection:** First customer complaint received via WhatsApp (**2h 20m** after impact began). |
| **13:30** | Root cause identified: deployed frontend is calling `http://localhost:8000/api` instead of `/api`. |
| **14:10** | Previous frontend version restored; service recovers (**4h 05m** total duration). `312` failed requests confirmed unrefunded. |

---

## 3. Root Cause & Contributing Factors

### Primary Cause
- A hardcoded development API base URL (`http://localhost:8000/api`) was deployed to the frontend in place of the relative reverse-proxied path (`/api`). From an end user's browser, `localhost:8000` points to the user's own machine rather than the application server.

### Open Unknown (Deduction Mechanism)
- **Unknown:** The incident brief does not establish **how** credits were deducted when every `Generate` request targeted `http://localhost:8000/api`. Those browser requests may never have reached the server. *(Assumption for reconciliation: original deduction records exist in the billing/credit ledger and can be joined to video-generation records by `user_id` and job/attempt identifier or timestamp window.)*

### Contributing Factors (Blameless System Analysis)
1. **Manual deployment without automated gates:** Nothing blocked `localhost` or `127.0.0.1` from shipping in frontend config.
2. **No synthetic canary:** No automated browser check clicked `Generate` after deployment, causing a **2h 20m** detection gap relying on WhatsApp.
3. **No billing/reconciliation alerting:** `312` unrefunded deductions accumulated without paging on-call.
4. **No Friday release guardrail:** A manual Friday deploy proceeded without a pre-verified rollback plan or required CI checks.

---

## 4. What Went Well / What Went Poorly

### What Went Well
- Rollback restored service within **40 minutes** of root-cause identification (`13:30` → `14:10 IST`).
- Sign-up flow remained available throughout the outage.

### What Went Poorly
- **Mean Time to Detect (MTTD):** `2h 20m` (customer WhatsApp report rather than automated monitoring).
- **Mean Time to Resolve (MTTR):** `3h 50m` from failure start (`10:20` → `14:10 IST`).
- **Billing integrity:** `312` failed attempts deducted credits without automatic refunds.
- **Forensic gap:** Correlation between frontend requests, credit deductions, and video creation was missing until logs were investigated manually.

---

## 5. Credit Refund Plan (312 Failed Attempts — Append-Only & Idempotent)

### Labeled Assumptions & Schema Reality
- **Assumption A1:** The incident window covers `10:05`–`14:10 IST` on the incident date (exact calendar date filled at execution time).
- **Assumption A2:** In this repository's schema (`db/init.sh`), `ledger` has **no `created_at` column**. Because `jobs` and the `reserve` row in `ledger` are inserted in the **same transaction** (`app/api.py`), the incident window is filtered on `jobs.created_at` joined via `ledger.job_id`.
- **Assumption A3:** Each unrefunded attempt corresponds to `abs(amount)` on its `reserve` row (`1` credit in this schema).
- **Assumption A4:** Refunds are executed by a privileged `owner` / reconciliation role (never by the `api` role, which is blocked from `grant`/`UPDATE`/`DELETE` on `ledger`).
- **Separate reconciliation required:** Deductions with **no matching `jobs` record** (`ledger.job_id IS NULL` or missing job row) cannot be matched by this query. Because the fictional incident's deduction mechanism is unknown (browser requests to `http://localhost:8000/api` may never have reached the server), any orphaned deductions must be investigated and reconciled separately against payment/audit logs.

### Step 1 — Read-Only Candidate Audit
Find `reserve` rows in the incident window whose job has **neither** a `settle` row **nor** a `release` row (excludes both succeeded/settled jobs and already-refunded jobs):

```sql
SELECT
  d.id          AS reserve_id,
  d.user_id,
  d.job_id,
  abs(d.amount) AS refund_amount,
  j.status      AS job_status,
  j.created_at  AS job_created_at
FROM ledger d
JOIN jobs j ON j.id = d.job_id
WHERE d.kind = 'reserve'
  AND d.amount < 0
  AND j.created_at >= '<INCIDENT_DATE> 10:05:00+05:30'
  AND j.created_at <= '<INCIDENT_DATE> 14:10:00+05:30'
  AND NOT EXISTS (
    SELECT 1 FROM ledger o
    WHERE o.job_id = d.job_id
      AND o.kind IN ('settle', 'release')
  )
ORDER BY d.id;
```

- **Gate:** Confirm the returned row count matches **`312`** before proceeding (investigate any discrepancy).

### Step 2 — Atomic Dry Run (`ROLLBACK`), Lock Jobs, and Rely on Existing Unique Constraints
No new `refund_key` column is needed: `db/init.sh` already enforces `UNIQUE(job_id, kind)` and the partial unique index `one_outcome ON ledger(job_id) WHERE kind IN ('settle','release')`, so a job can never be both settled and released or refunded twice.

In **one transaction**, lock the candidate `jobs` rows (`FOR UPDATE`), transition any still-`queued`/`running` jobs to `failed` (so a live worker calling `finish()` sees zero matching rows and cannot settle or release them later), and insert the `release` rows:

```sql
BEGIN;

WITH candidates AS (
  SELECT j.id AS job_id, d.user_id, abs(d.amount) AS refund_amount
  FROM jobs j
  JOIN ledger d ON d.job_id = j.id AND d.kind = 'reserve' AND d.amount < 0
  WHERE j.created_at >= '<INCIDENT_DATE> 10:05:00+05:30'
    AND j.created_at <= '<INCIDENT_DATE> 14:10:00+05:30'
    AND NOT EXISTS (
      SELECT 1 FROM ledger o
      WHERE o.job_id = j.id
        AND o.kind IN ('settle', 'release')
    )
  FOR UPDATE OF j
),
marked_failed AS (
  UPDATE jobs j
  SET status = 'failed', updated_at = now()
  FROM candidates c
  WHERE j.id = c.job_id
    AND j.status IN ('queued', 'running')
  RETURNING j.id
)
INSERT INTO ledger (user_id, job_id, kind, amount)
SELECT c.user_id, c.job_id, 'release', c.refund_amount
FROM candidates c
ON CONFLICT DO NOTHING;

-- Verify exact inserted row count = 312 and spot-check balances before committing
ROLLBACK;
```

### Step 3 — Commit & Verify Idempotency
1. After the dry run confirms the expected count, replace `ROLLBACK;` with `COMMIT;`.
2. Re-run the exact same transaction → confirm **`0` rows inserted** (existing unique constraints + `NOT EXISTS` prevent double refunds).
3. Re-run Step 1 → confirm **`0` candidates** remain.
4. Confirm Prometheus `credits_unreconciled == 0` and verify any orphaned deductions (`job_id IS NULL`) separately.

*(Verified on a scratch database with seeded `succeeded`, already-`released`, `queued`, and `running` jobs in `evidence/r01_refund_sql_test.txt`.)*

---

## 6. Corrective Actions (Prioritized with Owners)

| # | Corrective Action | Priority | Owner | Status in This Repo |
| --- | --- | --- | --- | --- |
| 1 | Replace hardcoded `http://localhost:8000/api` with relative `/api` in `web/config.js` behind Nginx reverse proxy. | **P0** | Frontend Lead | Done (`web/config.js`, `web/nginx.conf`). |
| 2 | Add automated CI/pre-deploy check (`scripts/check_frontend.py`) rejecting `localhost`, `127.0.0.1`, and unsafe DOM sinks in `web/`. | **P0** | Platform / CI Lead | Done (`scripts/check_frontend.py`, `.github/workflows/ci.yml`). |
| 3 | Deploy synthetic Playwright canary clicking `Generate` every 60s with `CanaryFailing` Prometheus alert (target MTTD < 2 min vs `2h 20m`). | **P0** | SRE / On-Call Lead | Done (`canary/canary.py`, `monitoring/alerts.yml`; `102.4s` verified in `evidence/fix2_localhost_break_test.txt`). |
| 4 | Execute append-only, dry-run-verified credit refund using `jobs.created_at`, locking candidate jobs (`FOR UPDATE`), and relying on existing `UNIQUE(job_id, kind)` + `one_outcome` constraints. | **P0** | Payments / Billing Lead | Plan documented & scratch-DB tested (`evidence/r01_refund_sql_test.txt`); applies to fictional incident only. |
| 5 | Investigate and confirm **how** credits were deducted when requests targeted `http://localhost:8000/api`; ensure billing deductions only occur server-side within an atomic job transaction. | **P1** | Backend Lead | Open for fictional incident *(actual repo uses atomic reservation + `one_outcome` unique index)*. |
| 6 | Require passing CI gates and rollback checklist for all deploys; freeze manual Friday deploys. | **P1** | Engineering Manager | Documented in `docs/runbook.md` (Release Gates). |
| 7 | Propagate `request_id` across `request`, `job_created`, and `enqueue_failed` API logs for faster incident correlation. | **P1** | Backend Lead | Done (`app/api.py`, `evidence/step5_request_id_trace.txt`). |
| 8 | Add Alertmanager external routing so `CanaryFailing` and `CreditsUnreconciled` page on-call instead of relying on WhatsApp complaints. | **P2** | SRE Lead | Done (`alertmanager v0.27.0` → `alert-logger` → Discord webhook from `.env`; `NoWorkers` firing/resolved HTTP `204` verified in `evidence/h22_noworkers_stop_and_kill_test.txt`). |
| 9 | Extend synthetic canary beyond a single replayed idempotency key to periodically verify full queue and worker video completion. | **P2** | SRE / QA Lead | Done (`canary/deep_canary.py`, every 10m with own user & alerts; `evidence/h11_deep_canary.txt`). |
