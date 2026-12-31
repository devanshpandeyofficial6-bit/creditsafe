"""Local Alertmanager webhook logger. Logs alerts to stdout; notifies NO person."""
from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"raw": raw}
        print(json.dumps({"ts": time.time(), "event": "alertmanager_webhook", "path": self.path, "payload": payload}), flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"logged"}')

    def log_message(self, format: str, *args) -> None:
        return


if __name__ == "__main__":
    print(json.dumps({"ts": time.time(), "event": "alert_logger_started", "port": 8088, "note": "no person is notified"}), flush=True)
    HTTPServer(("0.0.0.0", 8088), Handler).serve_forever()
