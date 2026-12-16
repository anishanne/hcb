#!/usr/bin/env bash
# Railway entry: dev-mode HCB on loopback, public traffic only through the allowlist proxy on $PORT.
set -e
cd /app
INNER=5000
export TEST_URL_HOST="localhost:$INNER" DISABLE_BOOTSNAP=1
# PR environments start with an empty Postgres: load the schema and seed it on first boot.
bin/rails db:prepare || echo "db:prepare failed; serving anyway"
rm -f tmp/pids/server.pid
RUBYOPT="-rbundler/setup -r/app/.railway/preload.rb" bundle exec rails s -b 127.0.0.1 -p "$INNER" &
RAILS=$!
trap 'kill $RAILS 2>/dev/null' EXIT
exec python3 -I /app/.railway/proxy.py "${PORT:-8080}" "$INNER"
