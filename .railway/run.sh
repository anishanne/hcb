#!/usr/bin/env bash
# The proxy answers the private gate while Rails starts.
set -e
cd /app
INNER=5000
export TEST_URL_HOST="localhost:$INNER"
export PREVIEW_BOOT_AT=$EPOCHREALTIME
rm -f tmp/pids/server.pid
echo "[railway] starting preview"

# Batch reads to keep file I/O parallel without launching a thousand processes.
if [[ -s tmp/railway-boot-files.txt ]]; then
  xargs -d '\n' -P32 -n256 cat < tmp/railway-boot-files.txt >/dev/null 2>&1 &
fi

# Reserve room for the objects allocated during boot to avoid repeated heap growth and GC.
RUBY_GC_HEAP_0_INIT_SLOTS=2300000 RUBY_GC_HEAP_1_INIT_SLOTS=400000 RUBY_GC_HEAP_2_INIT_SLOTS=100000 \
  RUBY_GC_MALLOC_LIMIT=100663296 RUBY_GC_OLDMALLOC_LIMIT=100663296 \
  ruby -r/app/.railway/server.rb bin/rails s -b 127.0.0.1 -p "$INNER" &
rails=$!
python3 -I /app/.railway/proxy.py "${PORT:-8080}" "$INNER" &
proxy=$!
trap 'kill "$rails" "$proxy" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM

# A failed Rails start must fail the container so Railway can restart it.
wait -n "$rails" "$proxy"
