# Architecture, Trust Boundaries, Attack Surface & Risk Heatmap

## 1. Architecture & Trust Boundaries

```mermaid
flowchart LR
  subgraph UNTRUSTED["Trust Boundary 1: Client / Browser (Untrusted)"]
    USER["User Browser"]
    SCRAPER["Abusive Client / Scraper"]
  end

  subgraph EDGE["Trust Boundary 2: Localhost Edge (127.0.0.1 only)"]
    ANUBIS["anubis v1.25.0 (PoW)\n127.0.0.1:18088:8080\nexempts CreditSafe-Canary/1.0"]
    WEB["web (Nginx 1.27.3-alpine)\n127.0.0.1:18080:80 & 18443:443\nCSP + Rate Limit 10r/s burst=20"]
    API["api (FastAPI + uvicorn, 1 worker)\nInternal only (:8000)\nargon2/sessions + Bearer SHA-256 + pool"]
  end

  subgraph INTERNAL["Trust Boundary 3: Internal Docker Network"]
    REDIS["redis (7-alpine, AOF)\nQueue: jobs"]
    WORKER["worker x20 (RQ)\nworker DB role"]
    SWEEPER["sweeper\nReconciler + metrics :9100"]
    DB["db (postgres 16-alpine)\nRLS + SECURITY DEFINER lookups\nappend-only ledger for api"]
  end

  subgraph OBS["Trust Boundary 4: Observability & Synthetic Checks"]
    CANARY["canary (Playwright)\nDEMO_TOKEN_B, fixed key\nmetrics :9200"]
    DEEPCANARY["deep-canary\nnew key every 10m\nmetrics :9201"]
    PROM["prometheus v2.54.1\n127.0.0.1:9090:9090"]
    AM["alertmanager v0.27.0\n127.0.0.1:9093:9093"]
    ALOG["alert-logger\nstdout + optional Discord webhook"]
    GRAF["grafana 11.3.1\n127.0.0.1:3000:3000"]
  end

  USER -->|"HTTP/HTTPS / + /api/*"| WEB
  USER -->|"PoW-protected HTTP"| ANUBIS
  ANUBIS --> WEB
  SCRAPER -.->|"429 throttled at Nginx / PoW at Anubis"| WEB
  WEB -->|"proxy_pass $api_upstream\n(dynamic DNS 127.0.0.11)"| API
  API -->|"api DB role (RLS)"| DB
  API -->|"enqueue"| REDIS
  REDIS --> WORKER
  WORKER -->|"worker DB role"| DB
  SWEEPER -->|"worker DB role"| DB
  SWEEPER -->|"inspect queue"| REDIS
  CANARY -->|"every 60s"| WEB
  DEEPCANARY -->|"every 10m"| WEB
  PROM -->|"scrape :8000/:9100/:9200/:9201"| API
  PROM --> SWEEPER
  PROM --> CANARY
  PROM --> DEEPCANARY
  PROM -->|"alerts"| AM
  AM -->|"webhook"| ALOG
  GRAF --> PROM
```

## 2. Attack Surface Map

| Entry Point | Exposure | Controls in Place | Gaps / Open Risks |
| --- | --- | --- | --- |
| `web` (`127.0.0.1:18080`) | Localhost host port | Strict CSP (`script-src 'self'`, `connect-src 'self'`), `nosniff`, `X-Frame-Options: DENY`, `no-referrer`, Nginx `limit_req 10r/s burst=20 nodelay` (`429`). | No Cloudflare/WAF/CDN. Shared NAT IPs share one rate-limit bucket. |
| `api` (internal `:8000` only) | Internal Docker network only (no host port) | Bearer token SHA-256 lookup, `pg_advisory_xact_lock`, PostgreSQL RLS (`api` role), `docs_url=None`. Direct host port `18000` removed (`F-18` fixed). | Demo tokens stand in for real auth/IdP. |
| `api` `/metrics` | Internal Docker network only (scraped by Prometheus) | Read-only Prometheus counters/histograms; no tokens exposed; no host port exposure. | No authentication on `/metrics` inside the internal Docker network. |
| `db` (`postgres:16-alpine`) | Internal Docker network only (no host port) | Separate `api` / `worker` roles; RLS enabled on `jobs` & `ledger`; `one_outcome` unique index; `api` blocked from `grant`/`UPDATE`/`DELETE` (`evidence/step5_db_security_test.txt`). | Secrets supplied via `.env` (no KMS/Vault rotation). |
| `redis` (`redis:7-alpine`) | Internal Docker network only (no host port) | No host port mapped; AOF persistence enabled. | No Redis AUTH password configured on internal network. |
| `prometheus` (`127.0.0.1:9090`) | Localhost host port | Bound to `127.0.0.1` only. 8 alert rules active. | No Alertmanager / external paging destination configured yet. |
| `grafana` (`127.0.0.1:3000`) | Localhost host port | Bound to `127.0.0.1` only; anonymous/signup disabled; password required from `.env`. | Verified live (`evidence/16_grafana_dashboard.png`); local auth only (no SSO). |

## 3. Risk Heatmap

| Likelihood \ Impact | Low | Medium | High / Critical |
| --- | --- | --- | --- |
| **High** | Shared-NAT `429` throttling during bursts | API accept latency `p95 ≈ 2.0s` (open limitation, not fixed by more workers) | Manual deploy with `localhost` API base *(mitigated by `check_frontend.py` + CSP + canary)* |
| **Medium** | Canary false comfort (single replayed key tests UI/API only, not workers) | Queue backlog under spike *(mitigated by scaling workers `5 → 20`)* | Stale Nginx DNS `502` after `api` recreate *(mitigated by `resolver 127.0.0.11`)* |
| **Low** | Benign `canary-fixed-key-0001` gitleaks false positive *(allowlisted narrowly)* | Transitive Python CVEs *(mitigated by `fastapi==0.165.2` + `starlette==1.10.0` + `pip-audit`)* | Cross-tenant data leak / ledger tampering *(blocked by PostgreSQL RLS + `GRANT`s, 5/5 tests pass)* |
