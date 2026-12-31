"""Local Alertmanager webhook logger with optional Discord webhook forwarding.

Reads DISCORD_WEBHOOK_URL from environment (.env). NEVER logs or returns the webhook URL.
If DISCORD_WEBHOOK_URL is unset, logs locally only and notifies NO person.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
ALLOW_TEST_WEBHOOK = os.environ.get("ALLOW_INSECURE_TEST_WEBHOOK", "0") == "1"


def _is_allowed_webhook(url: str) -> bool:
    if url.startswith("https://discord.com/api/webhooks/") or url.startswith("https://discordapp.com/api/webhooks/"):
        return True
    if ALLOW_TEST_WEBHOOK and url.startswith("http://127.0.0.1:"):
        return True
    return False


def _format_discord_message(payload: dict) -> str:
    alerts = payload.get("alerts") if isinstance(payload, dict) else None
    if not isinstance(alerts, list) or not alerts:
        status = payload.get("status", "unknown") if isinstance(payload, dict) else "unknown"
        return f"[CreditSafe] Alertmanager notification (status={status})"
    lines = []
    for a in alerts[:10]:
        st = str(a.get("status", "unknown")).upper()
        labels = a.get("labels") or {}
        name = labels.get("alertname", "unknown")
        svc = labels.get("job", "")
        lines.append(f"[{st}] {name}" + (f" ({svc})" if svc else ""))
    return "CreditSafe Alert:\n" + "\n".join(lines)


def _forward_discord(payload: dict) -> str:
    if not DISCORD_WEBHOOK_URL:
        print(json.dumps({"ts": time.time(), "event": "discord_unconfigured", "note": "no person is notified"}), flush=True)
        return "unconfigured"
    if not _is_allowed_webhook(DISCORD_WEBHOOK_URL):
        print(json.dumps({"ts": time.time(), "event": "discord_forward_rejected", "reason": "invalid_webhook_prefix"}), flush=True)
        return "rejected"
    data = json.dumps({"content": _format_discord_message(payload)[:1900]}).encode("utf-8")
    req = urllib.request.Request(
        DISCORD_WEBHOOK_URL,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "CreditSafe-AlertLogger/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(json.dumps({"ts": time.time(), "event": "discord_forward_ok", "http": resp.status}), flush=True)
            return "forwarded"
    except urllib.error.HTTPError as exc:
        print(json.dumps({"ts": time.time(), "event": "discord_forward_failed", "http": exc.code}), flush=True)
        return "failed"
    except Exception as exc:
        print(json.dumps({"ts": time.time(), "event": "discord_forward_failed", "error": type(exc).__name__}), flush=True)
        return "failed"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"raw": raw}
        print(json.dumps({"ts": time.time(), "event": "alertmanager_webhook", "path": self.path, "payload": payload}), flush=True)
        discord_state = _forward_discord(payload)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"status": "logged", "discord": discord_state}).encode("utf-8"))

    def log_message(self, format: str, *args) -> None:
        return


if __name__ == "__main__":
    configured = bool(DISCORD_WEBHOOK_URL)
    print(
        json.dumps({
            "ts": time.time(),
            "event": "alert_logger_started",
            "port": 8088,
            "discord_configured": configured,
            "note": "discord forwarding enabled" if configured else "no person is notified",
        }),
        flush=True,
    )
    HTTPServer(("0.0.0.0", 8088), Handler).serve_forever()
