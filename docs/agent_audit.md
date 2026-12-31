# Browser / Client-Facing Audit — `http://127.0.0.1:18080` *(Historical Snapshot)*

> **Historical Snapshot Notice**  
> This document records the client-facing state **before** later hardening fixes. Since this snapshot was taken: direct port `127.0.0.1:18000` was closed (`F-18`), `/certs/` and `/nginx.conf` were blocked with `404` (`H-15`), Anubis `v1.25.0` PoW was added (`H-12`), Cloudflare Tunnel/WAF was added (`H-17`), and `argon2` login + expiring sessions were added (`H-11`).

> **Scope & Transparency Statement**  
> **Not a black-box test.** The auditor had prior full access to this repository (`app/`, `web/`, `db/init.sh`, `docker-compose.yml`, `monitoring/`).  
> **Interactive browser agent did not complete.** The interactive browser subagent hit a safety-filter false positive on the user's open tab and stopped before reading `#token`. **All results below come from scripted (`urllib`) and headless Playwright probes** against the local stack (`http://127.0.0.1:18080`, plus direct-port exposure probes on `127.0.0.1:18000` and `127.0.0.1:8000`), using a temporary synthetic User B token (never printed or committed).  
> **Token handling:** No user token was read, printed, logged, or stored in any file or screenshot.  
> **No fixes were applied** during this audit.

---

## Audit Matrix (SEE / ACCESS / EXTRACT)

| Category | Surface | Attempt | Result | Control | Remaining Risk | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| **SEE** | Served static files (`/`, `/config.js`, `/app.js`, `/styles.css`, `/flow.svg`) | Fetch all client assets over `http://127.0.0.1:18080` | All returned `200 OK` (`2694`, `182`, `5987`, `3784`, `2395` bytes). No secrets, tokens, or internal URLs present (`config.js` contains only `apiBase: "/api"`). | Static read-only mount; `scripts/check_frontend.py` blocks `localhost`/`127.0.0.1` and unsafe DOM sinks. | Expected visibility: anyone can read frontend source logic and API paths. | `evidence/task2_audit_probes.txt` (Section 2) |
| **SEE** | HTTP response headers on `/` | Inspect response headers via `GET /` | `Server: nginx` (version hidden), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'`, `Cache-Control: no-cache`. | Nginx `server_tokens off;` and server-level `add_header` directives. | No HSTS (local HTTP only, no TLS). | `evidence/task2_audit_probes.txt` (Section 1) |
| **SEE** | Browser storage & cookies | Inspect `localStorage`, `sessionStorage`, `document.cookie` in Playwright | `localStorage_keys: []`, `sessionStorage_keys: []`, `has_cookie: False`. Token is kept only in the masked `<input type="password">` DOM element. | No persistent browser token storage; no cookies issued. | Shoulder-surfing / browser extension / DevTools access while typed in memory; no session expiry/revocation. | `evidence/task2_audit_probes.txt` (Section 6) |
| **SEE / ACCESS** | Cross-origin fetch from page (`http://127.0.0.1:18000/metrics`) | `fetch('http://127.0.0.1:18000/metrics')` inside the page | **Blocked by CSP** (`TypeError: Failed to fetch`; console: `violates the following Content Security Policy directive: "connect-src 'self'"`). | Strict CSP `connect-src 'self'`. | Protects browser scripts only; does not block non-browser clients calling `127.0.0.1:18000` directly. | `evidence/task2_audit_probes.txt` (Section 6) |
| **ACCESS** | Another user's job (`GET /api/jobs/a67ff5f9-7fce-4a2f-a65a-0bb9f4d9e3ce`) | Request with temporary synthetic User B token, and unauthenticated | Synthetic User B: **`404 {"detail":"not found"}`**. Unauthenticated: **`401`**. | PostgreSQL Row-Level Security (`own` policy on `jobs` for `api` role) + SHA-256 bearer auth. | Valid users can still send `GET /api/jobs/<uuid>` guesses until rate-limited (`429`). | `evidence/task2_audit_probes.txt` (Section 3) |
| **ACCESS** | Another user's credit history (`GET /api/ledger`) | Request with temporary synthetic User B token | **`200`** with `rows=0`, `contains_other_job=False` (User A's job `a67ff5f9-...` not exposed). | PostgreSQL RLS (`own_read` policy on `ledger` for `api` role). | Returns up to 100 latest rows per call; no pagination cursor if history grows large. | `evidence/task2_audit_probes.txt` (Section 3) |
| **ACCESS** | `/metrics`, `/docs`, `/redoc`, `/openapi.json` via `127.0.0.1:18080` | `GET` each path through Nginx | All returned `200 text/html` starting with `<!doctype html>` (Nginx SPA fallback to `index.html`, **not** metrics or OpenAPI). | Nginx proxies only `/api/`; FastAPI sets `docs_url=None, redoc_url=None, openapi_url=None`. | Mild ambiguity: scanners see HTTP `200` on `/metrics` and `/docs` unless inspecting `Content-Type`/body. | `evidence/task2_audit_probes.txt` (Section 4) |
| **ACCESS** | Direct host ports (`127.0.0.1:18000/metrics`, `127.0.0.1:18000/docs`, `127.0.0.1:8000/api/credits`) | Direct `curl` from localhost | `127.0.0.1:18000/metrics`: **`200`** (unauthenticated Prometheus metrics). `127.0.0.1:18000/docs`: **`404`**. `127.0.0.1:8000/api/credits`: `400 text/html` (unrelated host listener, not CreditSafe API). | API bound to `127.0.0.1:18000` only; FastAPI docs disabled. | **Open exposure on localhost:** `127.0.0.1:18000` bypasses Nginx rate limits and serves unauthenticated `/metrics` to any local process on the host. | Direct host probe output (Section 4 / Task 2 command output) |
| **EXTRACT** | Bulk unauthenticated requests (`50` concurrent `GET /api/credits` on `127.0.0.1:18080`) | Burst 50 requests across 25 concurrent threads | **`429`: `29`**, **`401`: `21`**, **`200`: `0`**. | Nginx `limit_req zone=api_limit burst=20 nodelay` (`10r/s`, HTTP `429`). | No Cloudflare, **no WAF, no bot challenge**. Rate limit is per-IP only; distributed clients across many IPs are not blocked globally. | `evidence/task2_audit_probes.txt` (Section 5) |

---

## Summary of Key Residual Risks

1. **Direct localhost API port (`127.0.0.1:18000`) bypasses Nginx** — serves unauthenticated `/metrics` and bypasses the `10r/s` Nginx rate limiter for local callers.
2. **No WAF, CDN, or bot challenge** — only per-IP Nginx rate limiting (`10r/s`, `burst=20 nodelay`) protects `127.0.0.1:18080`.
3. **Demo bearer tokens** — static tokens have no expiry, refresh, MFA, or self-service revocation.
4. **No interactive user-token verification in this run** — the audit verified cross-tenant isolation using a temporary synthetic User B token rather than the user's open tab token because of the browser subagent safety-filter stop.

---

## Hardening Branch Retry Audit (Unauthenticated Browser Subagent)

On the `hardening` branch, the interactive browser subagent was retried read-only with no credentials or user tokens against `http://127.0.0.1:18080/` and `http://127.0.0.1:18088/`. It completed without any safety-filter block:

- **`http://127.0.0.1:18080/`** (`200 OK`): Renders `CreditSafe`, tagline `Safe for your credits.` / `No video, no charge. Your credits are spent only on success.`, balance placeholder `Balance: enter token`, `flow.svg?v=2` (`688x182.11px`), `Generate a video` card, and `Where did my credit go?` card. All 5 static assets returned `200`, zero console errors, zero broken images.
- **Unauthenticated API checks on `http://127.0.0.1:18080`:**
  - `/api/credits` → `401 Unauthorized` (`{"detail":"unauthorized"}`)
  - `/api/ledger` → `401 Unauthorized` (`{"detail":"unauthorized"}`)
  - `/api/admin/summary` → `401 Unauthorized` (`{"detail":"unauthorized"}`)
  - `/docs` → `200 OK` (Nginx SPA fallback serving `index.html`, no OpenAPI docs exposed)
- **`http://127.0.0.1:18088/`** (`200 OK`): Serves the **Anubis `v1.25.0`** proof-of-work challenge page (`"Making sure you're not a bot!"`, `Difficulty: 4`).
- **Screenshot:** `evidence/22_browser_audit_anubis_challenge.png` (host-verified).
