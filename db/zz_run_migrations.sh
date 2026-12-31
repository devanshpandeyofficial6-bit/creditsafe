#!/bin/bash
set -e
# Runs all repeatable SQL migrations in order after init.sh on a fresh install.
for f in /migrations/*.sql; do
  [ -e "$f" ] || continue
  echo "Applying migration: $f"
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$f"
done
