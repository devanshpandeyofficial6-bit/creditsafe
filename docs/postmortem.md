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

### Labeled Assumptions
- **Assumption A1:** The incident window covers `10:05`–`14:10 IST` on the incident date (exact calendar date to be filled at execution time).
- **Assumption A2:** Original credit deduction records exist in `ledger` (e.g. `kind = 'reserve'` or equivalent debit record) with a unique `deduction_id` / `id` and `job_id`.
- **Assumption A3:** Successful video deliveries are durably recorded in `videos` / `jobs` (`status = 'succeeded'`, or matching delivery table in production) and can be matched against original deduction records.
- **Assumption A4:** Each unrefunded failed attempt corresponds to exactly `1` deducted credit (must be verified from `abs(amount)` on each original deduction row before executing).
- **Assumption A5:** Refunds are executed by a privileged reconciliation/owner role (never by the `api` role, which is blocked from `grant`/`UPDATE`/`DELETE` on `ledger` in `evidence/step5_db_security_test.txt`).

### Step 1 — Match Original Deduction Records Against Successful Videos (Read-Only)
Build the exact candidate set directly from the **original deduction records**, excluding any deduction matched to a **successful video** or already refunded:

```sql
-- Read-only audit: list original deductions in the incident window with NO successful video
-- and NO existing refund keyed to that deduction.
SELECT
  d.id           AS original_deduction_id,
  d.user_id,
  d.job_id,
  abs(d.amount)  AS refund_amount,
  d.created_at   AS deducted_at,
  j.status       AS job_status
FROM ledger d
LEFT JOIN jobs j
  ON j.id = d.job_id
 AND j.status = 'succeeded'      -- Assumption A3: replace with video delivery table if separate
LEFT JOIN ledger r
  ON r.refund_key = 'incident-friday-refund:' || d.id::text  -- unique refund key
WHERE d.kind = 'reserve'         -- Assumption A2: original debit/deduction kind
  AND d.amount < 0
  AND d.created_at >= '<INCIDENT_DATE> 10:05:00+05:30'
  AND d.created_at <= '<INCIDENT_DATE> 14:10:00+05:30'
  AND j.id IS NULL               -- NO matching successful video
  AND r.id IS NULL               -- NOT already refunded
ORDER BY d.id;
```

- **Gate:** Confirm the returned row count matches **`312`** (and investigate any discrepancy before proceeding). Save the exported list of `original_deduction_id` / `user_id` to an internal ticket, never to public Git.

### Step 2 — Enforce a Unique Refund Key & Run a Dry Run
Before issuing any refund, ensure the ledger (or a dedicated `credit_refunds` table) enforces a **unique refund key** so the script can **never pay twice**:

```sql
-- Schema prerequisite (if not already present; use a separate credit_refunds table
-- if ledger schema cannot be altered):
-- ALTER TABLE ledger ADD COLUMN IF NOT EXISTS refund_key text;
-- CREATE UNIQUE INDEX IF NOT EXISTS uniq_refund_key ON ledger (refund_key) WHERE refund_key IS NOT NULL;
```

Run the exact refund **inside a rolled-back dry run** first:

```sql
BEGIN;

WITH candidates AS (
  SELECT d.id AS original_deduction_id, d.user_id, d.job_id, abs(d.amount) AS refund_amount
  FROM ledger d
  LEFT JOIN jobs j ON j.id = d.job_id AND j.status = 'succeeded'
  WHERE d.kind = 'reserve'
    AND d.amount < 0
    AND d.created_at >= '<INCIDENT_DATE> 10:05:00+05:30'
    AND d.created_at <= '<INCIDENT_DATE> 14:10:00+05:30'
    AND j.id IS NULL
)
INSERT INTO ledger (user_id, job_id, kind, amount, refund_key)
SELECT
  c.user_id,
  c.job_id,
  'release',
  c.refund_amount,
  'incident-friday-refund:' || c.original_deduction_id::text
FROM candidates c
ON CONFLICT (refund_key) WHERE refund_key IS NOT NULL DO NOTHING;

-- Verify exact row count = 312 and sample balances before committing
ROLLBACK;
```

### Step 3 — Execute & Verify Idempotency
1. Only after the dry run confirms **`312`** exact rows and spot-checks match finance expectations, replace `ROLLBACK;` with `COMMIT;`.
2. Re-run the exact same script a second time → confirm **`0` rows inserted** (proves the unique `refund_key` prevents double payment).
3. Re-run the Step 1 read-only audit query → confirm **`0` unrefunded deductions** remain.
4. Confirm Prometheus `credits_unreconciled == 0` and notify affected users with a concise summary of refunded credits.

---

## 6. Corrective Actions (Prioritized with Owners)

| # | Corrective Action | Priority | Owner | Status in This Repo |
| --- | --- | --- | --- | --- |
| 1 | Replace hardcoded `http://localhost:8000/api` with relative `/api` in `web/config.js` behind Nginx reverse proxy. | **P0** | Frontend Lead | Done (`web/config.js`, `web/nginx.conf`). |
| 2 | Add automated CI/pre-deploy check (`scripts/check_frontend.py`) rejecting `localhost`, `127.0.0.1`, and unsafe DOM sinks in `web/`. | **P0** | Platform / CI Lead | Done (`scripts/check_frontend.py`, `.github/workflows/ci.yml`). |
| 3 | Deploy synthetic Playwright canary clicking `Generate` every 60s with `CanaryFailing` Prometheus alert (target MTTD < 2 min vs `2h 20m`). | **P0** | SRE / On-Call Lead | Done (`canary/canary.py`, `monitoring/alerts.yml`; `102.4s` verified in `evidence/fix2_localhost_break_test.txt`). |
| 4 | Execute append-only, dry-run-verified, unique-`refund_key` credit refund for all `312` matched deductions. | **P0** | Payments / Billing Lead | Plan documented (Section 5); applies to fictional incident only. |
| 5 | Investigate and confirm **how** credits were deducted when requests targeted `http://localhost:8000/api`; ensure billing deductions only occur server-side within an atomic job transaction. | **P1** | Backend Lead | Open for fictional incident *(actual repo uses atomic reservation + `one_outcome` unique index)*. |
| 6 | Require passing CI gates and rollback checklist for all deploys; freeze manual Friday deploys. | **P1** | Engineering Manager | Documented in `docs/runbook.md` (Release Gates). |
| 7 | Propagate `request_id` across `request`, `job_created`, and `enqueue_failed` API logs for faster incident correlation. | **P1** | Backend Lead | Done (`app/api.py`, `evidence/step5_request_id_trace.txt`). |
| 8 | Add Alertmanager external routing (Slack/Email/PagerDuty) so `CanaryFailing` and `CreditsUnreconciled` page on-call instead of relying on WhatsApp complaints. | **P2** | SRE Lead | Open / Untested (no Alertmanager configured yet). |
| 9 | Extend synthetic canary beyond a single replayed idempotency key to periodically verify full queue and worker video completion. | **P2** | SRE / QA Lead | Open (`README.md` Known limitations). |
