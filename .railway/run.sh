#!/usr/bin/env bash
# Railway entry: dev-mode HCB on loopback behind proxy.py on $PORT, which only the gate service can reach.
set -e
cd /app
INNER=5000
export TEST_URL_HOST="localhost:$INNER"
rm -f tmp/pids/server.pid
# Read the files a boot opens (listed at build, see Dockerfile) in parallel while Postgres wakes: after sleep the
# disk is cold and Ruby would read them one at a time.
[ -f tmp/railway-boot-files.txt ] && { xargs -d '\n' -P128 -n20 cat < tmp/railway-boot-files.txt >/dev/null 2>&1 & }
(
  # Postgres may be asleep too (it wakes in well under a second), so wait for it before deciding it's empty.
  export PGCONNECT_TIMEOUT=3
  until psql "$DATABASE_URL" -tAc "select 1" >/dev/null 2>&1; do
    [ "$SECONDS" -ge 120 ] && break
    [ -z "$WAITED" ] && echo "[railway] waiting for postgres" && WAITED=1
    sleep 0.2
  done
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
  # Reserve room for the objects allocated during boot to avoid repeated heap growth and GC.
  export RUBY_GC_HEAP_0_INIT_SLOTS=1500000 RUBY_GC_HEAP_1_INIT_SLOTS=400000 RUBY_GC_HEAP_2_INIT_SLOTS=100000
  exec ruby -r/app/.railway/preload.rb bin/rails s -b 127.0.0.1 -p "$INNER"
) &
RAILS=$!
# Serve a first page ourselves (it loads routes, views and app code) before the starting page reloads, so the
# visitor's first page doesn't pay for it. proxy.py tells the starting page to reload once this file exists.
rm -f tmp/railway-warm
( until curl -s -o /dev/null "http://127.0.0.1:$INNER/up"; do sleep 0.2; done
  status=$(curl -sS -o /dev/null -w "%{http_code}" -H "Host: localhost:$INNER" "http://127.0.0.1:$INNER/users/auth") || status=000
  echo "[railway] warm-up HTTP $status after ${SECONDS}s"
  touch tmp/railway-warm ) &
trap 'kill $RAILS 2>/dev/null' EXIT
# The proxy listens right away and shows a "starting" page until Rails answers.
exec python3 -I /app/.railway/proxy.py "${PORT:-8080}" "$INNER"
