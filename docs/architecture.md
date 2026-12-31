# Architecture, Trust Boundaries, Attack Surface & Risk Heatmap

## 1. System Architecture

```mermaid
flowchart LR
  subgraph CLIENTS["Clients"]
    USER["User Browser"]
    SCRAPER["Automated Client / Scraper"]
  end

  subgraph EDGE["Edge (127.0.0.1 only)"]
    ANUBIS["anubis v1.25.0 (PoW)\n127.0.0.1:18088 -> 10.250.0.10\nNo UA ALLOW bypass"]
    WEB["web (Nginx 1.27.3-alpine)\n127.0.0.1:18080:80 / 18443:443\n10.250.0.20 (real_ip from 10.250.0.10)"]
  end

  subgraph APP["Application & Queue (internal only)"]
    API["api (FastAPI, 1 uvicorn worker)\n:8000, psycopg-pool==3.3.4"]
    REDIS["redis 7-alpine (AOF)\n:6379, requirepass"]
    WORKER["worker x20 (RQ)\nttl=60s, hb_interval=15s"]
    SWEEPER["sweeper\nheartbeat <=90s + metrics :9100"]
    DB["db (postgres 16-alpine)\n:5432, RLS + SECURITY DEFINER"]
  end

  subgraph MON["Monitoring & Synthetic Checks"]
    CANARY["canary (Playwright, 60s)\nmetrics :9200"]
    DEEPCANARY["deep-canary (new key, 10m)\nmetrics :9201"]
    PROM["prometheus v2.54.1\n127.0.0.1:9090 (16 alert rules)"]
    AM["alertmanager v0.27.0\n127.0.0.1:9093"]
    ALOG["alert-logger\nstdout + Discord webhook"]
    GRAF["grafana 11.3.1\n127.0.0.1:3000"]
  end

  USER -->|"PoW HTTP"| ANUBIS
  ANUBIS -->|"X-Real-IP from 10.250.0.10"| WEB
  USER -->|"direct HTTP/HTTPS (dev)"| WEB
  SCRAPER -.->|"429 / PoW"| WEB
  WEB -->|"proxy_pass $api_upstream"| API
  API -->|"api role"| DB
  API -->|"enqueue"| REDIS
  REDIS --> WORKER
  WORKER -->|"worker role"| DB
  SWEEPER -->|"worker role"| DB
  SWEEPER -->|"inspect queue"| REDIS
  CANARY -->|"http://web:80"| WEB
  DEEPCANARY -->|"http://web:80"| WEB
  PROM --> API
  PROM --> SWEEPER
  PROM --> CANARY
  PROM --> DEEPCANARY
  PROM --> AM
  AM --> ALOG
  GRAF --> PROM
```

## 2. Security Trust Boundaries (Assets, Threats, Controls & Evidence)

```mermaid
flowchart TB
  subgraph TB1["TB1: Untrusted Internet / Localhost Client"]
    A1["Threats: Scraping, credential stuffing,\nheader spoofing, XSS, localhost API bug\nEvidence: step4_scraping_test.txt, r03, r04"]
  end

  subgraph TB2["TB2: Edge Proxy (Anubis + Nginx)"]
    C2["Assets: Web UI, /api/* route\nControls: PoW (no UA bypass), CSP,\nlimit_req 10r/s burst=20 (429),\nset_real_ip_from 10.250.0.10 (X-Real-IP)\nEvidence: r03, r04, fix2, step4_k6_after"]
  end

  subgraph TB3["TB3: Application & Auth Boundary (api)"]
    C3["Assets: User sessions, admin endpoint,\ncredit reservation & job enqueue\nControls: argon2 + expiring sessions + lockout,\nper-user cap (3), RBAC (403), internal-only :8000\nEvidence: h03, h04, h12, step7_f18"]
  end

  subgraph TB4["TB4: Data & Queue Boundary (db + redis)"]
    C4["Assets: users, auth_credentials, auth_sessions,\njobs, append-only ledger, RQ queue\nControls: RLS + one_outcome index,\nSECURITY DEFINER lookups (REVOKE SELECT),\nRedis requirepass (NOAUTH refused)\nEvidence: h01, h12, h21, step5_db_security"]
  end

  subgraph TB5["TB5: Observability & Paging Boundary"]
    C5["Assets: Metrics, alerts, Discord webhook\nControls: 16 rules, heartbeat-based workers_alive,\nno webhook URL logged, Grafana auth\nEvidence: h06, h11, h14, h22, 23, 24, 25_grafana"]
  end

  TB1 -->|"Untrusted input"| TB2
  TB2 -->|"Validated proxy headers"| TB3
  TB3 -->|"Least-privilege SQL / AUTH"| TB4
  TB4 -.->|"Metrics & alerts"| TB5
  TB3 -.->|"Metrics & logs"| TB5
```

## 3. Attack Surface Map

| Entry Point | Exposure | Controls in Place | Gaps / Open Risks |
| --- | --- | --- | --- |
| `anubis` (`127.0.0.1:18088`) | Localhost host port | SHA-256 PoW (`v1.25.0`), **no UA ALLOW bypass**, overwrites `X-Real-IP` from socket IP. | Cannot stop JS-capable headless browsers, credentialed abuse, or volumetric DDoS. HTTP only on `18088`. |
| `web` (`127.0.0.1:18080`, `18443`) | Localhost host ports | Strict CSP, `nosniff`, `X-Frame-Options: DENY`, `no-referrer`, `limit_req 10r/s burst=20 nodelay` (`429`), `set_real_ip_from 10.250.0.10`. | No Cloudflare/WAF/CDN. Direct `18080`/`18443` bypass Anubis PoW; `18443` uses a self-signed cert. |
| `api` (internal `:8000` only) | Internal Docker network only | `argon2` login + expiring sessions + lockout, SHA-256 bearer lookup, `pg_advisory_xact_lock`, per-user cap `3`, RBAC `user`/`admin`, `docs_url=None`. Direct port `18000` removed (`F-18`). | Unauthenticated `/metrics` inside internal Docker network. |
| `db` (`postgres:16-alpine`) | Internal Docker network only | Separate `api`/`worker` roles; RLS on `jobs` & `ledger`; `one_outcome` index; `SECURITY DEFINER` lookups (`REVOKE SELECT` on `users`, `auth_credentials`, `auth_sessions`). | Secrets from `.env` (no KMS/Vault rotation). |
| `redis` (`redis:7-alpine`) | Internal Docker network only | No host port mapped; AOF enabled; `requirepass` (`REDIS_PASSWORD` from `.env`, `NOAUTH` verified). | No TLS inside internal Docker network. |
| `prometheus` (`127.0.0.1:9090`) & `alertmanager` (`127.0.0.1:9093`) | Localhost host ports | Bound to `127.0.0.1` only. `16` alert rules active; Alertmanager forwards to `alert-logger` → Discord webhook. | No auth or TLS on localhost `:9090`/`:9093`. |
| `grafana` (`127.0.0.1:3000`) | Localhost host port | Bound to `127.0.0.1` only; anonymous/signup disabled; password required from `.env`. | Local auth only (no SSO); HTTP only on localhost. |

## 4. Risk Heatmap

| Likelihood \ Impact | Low | Medium | High / Critical |
| --- | --- | --- | --- |
| **High** | Shared-NAT `429` throttling during bursts | API accept latency under burst (`p95 = 788.31ms` pooled vs `1.33s` unpooled; 1 uvicorn worker) | Manual deploy with `localhost` API base *(mitigated by `check_frontend.py` + CSP + canaries)* |
| **Medium** | Self-signed TLS warning on `18443` | Queue backlog under spike *(mitigated by 20 workers + per-user cap of 3)* | Stale RQ workers hiding `NoWorkers` *(fixed in `H-14`: TTL `60s`, heartbeat `<=90s`)* |
| **Low** | Narrow `gitleaks` canary-key allowlist | Transitive Python / image CVEs *(mitigated by `pip-audit` + Trivy `HIGH,CRITICAL`)* | Cross-tenant leak / ledger tampering *(blocked by RLS + `SECURITY DEFINER` + `one_outcome`)* |
