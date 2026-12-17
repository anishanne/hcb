#!/usr/bin/env bash
# Only the gate is public. Puma listens on Railway's private network.
set -e
cd /app
export TEST_URL_HOST="${PREVIEW_GATE_HOST:?missing public gate hostname}"
export PREVIEW_BOOT_AT=$EPOCHREALTIME
rm -f tmp/pids/server.pid
echo "[railway] starting preview"

# The sealed workspace token is only for the base dashboard.
dashboard=
if [[ ${RAILWAY_ENVIRONMENT_NAME:-} == preview-base ]]; then
  python3 -I .railway/dashboard.py &
  dashboard=$!
fi
unset RAILWAY_API_TOKEN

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

# Use a dual-stack listener for both IPv6-only and dual-stack Railway networks.
export RUBY_GC_HEAP_0_INIT_SLOTS=1500000 RUBY_GC_HEAP_1_INIT_SLOTS=400000 RUBY_GC_HEAP_2_INIT_SLOTS=100000
server=(ruby -r/app/.railway/server.rb bin/rails s -b :: -p "${PORT:-8080}")
if [[ -z $dashboard ]]; then
  exec "${server[@]}"
fi

# On the base, stop the container if either process exits.
"${server[@]}" &
rails=$!
trap 'kill "$rails" "$dashboard" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM
wait -n "$rails" "$dashboard"
exit 1
