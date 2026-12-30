#!/usr/bin/env python3
"""Static check for web/: fails on hardcoded localhost/127.0.0.1 or unsafe DOM sinks."""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"

FORBIDDEN_HOSTS = re.compile(r"\b(localhost|127\.0\.0\.1)\b", re.IGNORECASE)
UNSAFE_DOM_SINKS = re.compile(
    r"\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write)\b"
)
SCAN_SUFFIXES = {".js", ".html", ".htm", ".css", ".conf"}


def main() -> int:
    if not WEB_DIR.is_dir():
        print(f"FAIL: missing directory {WEB_DIR}")
        return 1

    config_js = WEB_DIR / "config.js"
    if not config_js.is_file():
        print(f"FAIL: missing {config_js}")
        return 1

    config_text = config_js.read_text(encoding="utf-8")
    if "apiBase" not in config_text:
        print("FAIL: web/config.js must define apiBase")
        return 1

    errors: list[str] = []
    files = sorted(p for p in WEB_DIR.rglob("*") if p.is_file() and p.suffix.lower() in SCAN_SUFFIXES)
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            is_comment = stripped.startswith("//") or stripped.startswith("#") or stripped.startswith("<!--")
            if not is_comment and FORBIDDEN_HOSTS.search(line):
                errors.append(f"{rel}:{lineno}: forbidden host reference (localhost/127.0.0.1): {stripped}")
            if not is_comment and path.suffix.lower() in {".js", ".html", ".htm"} and UNSAFE_DOM_SINKS.search(line):
                errors.append(f"{rel}:{lineno}: unsafe DOM sink detected: {stripped}")

    if errors:
        print("FAIL: frontend check failed:")
        for err in errors:
            print("  " + err)
        return 1

    print(f"PASS: checked {len(files)} file(s) in web/ (no localhost/127.0.0.1, no unsafe DOM sinks, config.js defines apiBase)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
