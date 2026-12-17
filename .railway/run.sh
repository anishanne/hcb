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
  (
    # Bootsnap still checks the original file's metadata on a cache hit.
    xargs -r -d '\n' -P16 -n256 stat --printf='' -- 2>/dev/null < tmp/railway-boot-paths.txt &
    paths=$!
    if xargs -d '\n' -P32 -n128 cat < tmp/railway-boot-files.txt >/dev/null 2>&1 && wait "$paths"; then
      echo "[railway] prefetch finished"
    else
      echo "[railway] prefetch incomplete, continuing"
    fi
  ) &
fi

# Keep the heap small enough that filling it doesn't compete with prefetch.
RUBY_GC_HEAP_0_INIT_SLOTS=1500000 RUBY_GC_HEAP_1_INIT_SLOTS=400000 RUBY_GC_HEAP_2_INIT_SLOTS=100000 \
  ruby -r/app/.railway/server.rb bin/rails s -b 127.0.0.1 -p "$INNER" &
rails=$!
python3 -I /app/.railway/proxy.py "${PORT:-8080}" "$INNER" &
proxy=$!
trap 'kill "$rails" "$proxy" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM

# A failed Rails start must fail the container so Railway can restart it.
wait -n "$rails" "$proxy"
