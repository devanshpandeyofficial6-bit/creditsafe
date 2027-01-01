# Cloudflare Tunnel Setup (`creditsafe.dpdns.org` — Locally Managed)

## Why Locally Managed?
Zero Trust dashboard tunnels asked for a payment card. Locally managed `cloudflared` tunnels require **no card**, keep `cert.pem` and tunnel credentials **outside the repository** (`../creditsafe-cloudflared`), and mount **only** `config.yml` and `credentials.json` **read-only** (`:ro`) into the running container (`cert.pem` is never mounted into the runtime container).

## Local Stack Architecture
- `cloudflared` (`cloudflare/cloudflared:2026.2.0`) runs under the Compose **`tunnel`** profile (`docker compose --profile tunnel up -d cloudflared`).
- Dedicated Docker network `cf_tunnel` (`10.251.0.0/24`) with static IPs:
  - `cloudflared`: `10.251.0.10`
  - `web`: `10.251.0.20`
- Nginx listens on internal port **`8081`** (not published on the host), trusts `CF-Connecting-IP` **only** from `10.251.0.10`, and applies the same `/api/` proxy, rate limit (`10r/s`, `burst=20 nodelay`, HTTP `429`), security headers, and `/certs/` + `/nginx.conf` `404` deny rules.

## One-Time Setup Commands (run outside the repo)
```powershell
$dir = "C:\Users\devansh pandey\creditsafe-cloudflared"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

# 1. Authenticate (opens browser URL; saves cert.pem outside the repo)
docker run --rm -v "${dir}:/home/nonroot/.cloudflared" cloudflare/cloudflared:2026.2.0 tunnel login

# 2. Create tunnel (saves <TUNNEL_ID>.json outside the repo)
docker run --rm -v "${dir}:/home/nonroot/.cloudflared" cloudflare/cloudflared:2026.2.0 tunnel create creditsafe-local

# 3. Route DNS CNAME to the tunnel
docker run --rm -v "${dir}:/home/nonroot/.cloudflared" cloudflare/cloudflared:2026.2.0 tunnel route dns --overwrite-dns creditsafe-local creditsafe.dpdns.org
```

Create `config.yml` inside `$dir` (never commit `cert.pem`, `credentials.json`, or `config.yml` with real tunnel IDs if private):
```yaml
tunnel: <TUNNEL_ID>
credentials-file: /etc/cloudflared/credentials.json

ingress:
  - hostname: creditsafe.dpdns.org
    service: http://web:8081
  - service: http_status:404
```

Copy `<TUNNEL_ID>.json` to `credentials.json` inside `$dir`. Optionally set `CLOUDFLARED_DIR` in your environment if stored elsewhere (defaults to `../creditsafe-cloudflared`).

## Start the Tunnel
```powershell
docker compose --profile tunnel up -d cloudflared
docker compose --profile tunnel logs --tail 20 cloudflared
```

## WAF & Bot Settings (Cloudflare Dashboard, Free Plan)
- **WAF Rate Limiting Rule:** `URI Path` starts with `/api/` → `10` requests per `10s` → `Block` — **verified** (`20` requests blocked, `evidence/r11_cloudflare_waf_retest.txt`, `evidence/r12_cloudflare_security_events_sanitized.json`).
- **Managed Rules:** Blocked `1` outside `POST /` flagged as `CVE-2025-55182` (`evidence/r12_cloudflare_security_events_sanitized.json`; does not claim the app was vulnerable or confirm an attack).
- **Bot Fight Mode:** **Enabled; tested (`evidence/t07_bot_fight_mode_test.txt`) — did NOT challenge 6 simple scripted HTTP requests** (`cf-mitigated=None`).
- **Custom WAF Rule (`Block scripted bot user agents` → Managed Challenge):** Matches empty UA, `curl/`, `python-requests`, `headlesschrome`, and `wget/`. **Verified before/after (`evidence/t07` → `evidence/t10_cloudflare_custom_waf_bot_rule_test.txt`):** normal Chrome UA passed (`200`, `cf-mitigated=None`), while `curl/`, `python-requests`, `HeadlessChrome`, and empty UA all returned **`HTTP 403` (`cf-mitigated=challenge`)** on `/` and `/api/credits`. *(Honest limit: User-Agent rules stop unspoofed scripts only; spoofed full-browser UAs still require JS/TLS fingerprinting such as Anubis on `:18088` or paid Bot Management.)*
- *(No Security Events screenshot is stored in `evidence/`; verification relies on the sanitized JSON export `r12_cloudflare_security_events_sanitized.json`.)*
