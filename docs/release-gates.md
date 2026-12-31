# Release Gates

These gates match what `.github/workflows/ci.yml` actually enforces on every push and pull request. No finding is suppressed and no threshold is weakened.

## CI-Enforced Gates (Blocking)

| Gate / Job | Tool & Pinned Version | Exact Blocking Rule |
| --- | --- | --- |
| `frontend-check` | `python scripts/check_frontend.py` (Python `3.12`) | Fails (exit `1`) on `localhost` or `127.0.0.1` in `web/`, unsafe DOM sinks (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`), or missing `apiBase` in `web/config.js`. |
| `secret-scan` | `ghcr.io/gitleaks/gitleaks:v8.21.2` | Scans checked-out branch (`--log-opts="HEAD"`) with `--config /repo/.gitleaks.toml --redact --no-banner --exit-code 1`. Fails on any secret leak. Allowlist contains only the non-secret synthetic canary idempotency keys (`^canary-fixed-key-0001$` and `^deep-canary-[0-9a-f-]{36}$`). |
| `dependency-scan` | `pip-audit==2.7.3` | Runs `pip-audit -r requirements.txt --strict` and `pip-audit -r canary/requirements.txt --strict`. Fails on any known Python package vulnerability. |
| `image-scan` | `aquasecurity/trivy-action@57a97c7e7821a5776cebc9bb87c984fa69cba8f1` (`v0.35.0`, unaffected by CVE-2026-33634) + Trivy binary `v0.76.2` | Builds `creditsafe-api:ci` and `creditsafe-canary:ci` and fails (`exit-code: "1"`) on any fixable **`HIGH` or `CRITICAL`** OS or library vulnerability (`severity: HIGH,CRITICAL`, `ignore-unfixed: true`). **LOW and MEDIUM findings and unfixed CVEs do not block the build.** |

## Pinned GitHub Actions

- `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683` (`v4.2.2`)
- `actions/setup-python@0b93645e9fea7318ecaed2b359559ac225c90a2b` (`v5.3.0`)
- `aquasecurity/trivy-action@57a97c7e7821a5776cebc9bb87c984fa69cba8f1` (`v0.35.0`)

## Pre-Release Local Checks (Recommended Alongside CI)

- `python tests/test_db_security.py` — 5/5 PostgreSQL `api`-role RLS/RBAC invariants.
- `docker compose exec -T api python -u tests/smoke.py` — end-to-end idempotency, tenant isolation, and refund verification.
- `docker compose logs --tail 20 canary` — confirm `canary_ok` (`http=202`).
- `http://localhost:9090/alerts` — confirm all 16 alert rules are `inactive`.

## Notes

- Locally managed **Cloudflare Tunnel** (`creditsafe.dpdns.org`, `--profile tunnel`) provides edge TLS, WAF `/api/` rate limiting (`20` blocks verified in `evidence/r12_cloudflare_security_events_sanitized.json`), Managed Rules, and Bot Fight Mode (enabled, effect untested). Local dev also has Nginx rate limits (`api_limit 10r/s burst=20`, `login_limit 1r/s burst=5`) and Anubis `v1.25.0` (`127.0.0.1:18088`, no UA bypass).
- A passing CI run does **not** prove queue or worker execution beyond local `tests/smoke.py` and the deep canary (`canary/deep_canary.py`).
