#!/usr/bin/env bash
# Railway entry: dev-mode HCB on loopback behind proxy.py on $PORT, which only the gate service can reach.
set -e
cd /app
INNER=5000
export TEST_URL_HOST="localhost:$INNER"
rm -f tmp/pids/server.pid
(
  # Postgres may be asleep too; waking it takes a few seconds, so wait for it before deciding it's empty.
  for i in $(seq 1 60); do psql "$DATABASE_URL" -tAc "select 1" >/dev/null 2>&1 && break; echo "[railway] waiting for postgres ($i)"; sleep 2; done
  # PR environments start with an empty Postgres: load the schema and seed it once. psql is much faster than booting Rails to check.
  if ! psql "$DATABASE_URL" -tAc "select 1 from schema_migrations limit 1" >/dev/null 2>&1; then
    echo "[railway] empty database, running db:prepare"
    bin/rails db:prepare || echo "[railway] db:prepare failed; serving anyway"
  elif [ -n "$(comm -23 <(ls db/migrate | grep -o '^[0-9]*' | sort -u) <(psql "$DATABASE_URL" -tAc "select version from schema_migrations" | sort -u))" ]; then
    # A push added migrations: only boot Rails for db:migrate when one is actually missing.
    echo "[railway] pending migrations, running db:migrate"
    bin/rails db:migrate || echo "[railway] db:migrate failed; serving anyway"
  fi
  echo "[railway] starting rails"
  RUBYOPT="-rbundler/setup -r/app/.railway/preload.rb" exec bundle exec rails s -b 127.0.0.1 -p "$INNER"
) &
RAILS=$!
trap 'kill $RAILS 2>/dev/null' EXIT
# The proxy listens right away and shows a "starting" page until Rails answers.
exec python3 -I /app/.railway/proxy.py "${PORT:-8080}" "$INNER"
