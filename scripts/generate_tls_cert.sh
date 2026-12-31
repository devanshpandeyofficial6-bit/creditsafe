#!/usr/bin/env bash
# Generates a local self-signed TLS certificate in web/certs/ (gitignored, never committed).
set -euo pipefail
mkdir -p web/certs
docker run --rm -v "$(pwd)/web/certs:/certs" alpine:3.20 sh -c \
  'apk add --no-cache openssl >/dev/null && openssl req -x509 -nodes -days 365 -newkey rsa:2048 -keyout /certs/localhost.key -out /certs/localhost.crt -subj "/CN=127.0.0.1" -addext "subjectAltName=DNS:localhost,DNS:web,IP:127.0.0.1"'
echo "Generated web/certs/localhost.crt and web/certs/localhost.key (gitignored)"
