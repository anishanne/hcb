#!/usr/bin/env bash
# A sleeping VM loses its disk cache. Trace a boot in the image so run.sh can
# read the same files in parallel. Include views that a login request will use.
set -euo pipefail
trace=$(mktemp)
trap 'rm -f "$trace"' EXIT
strace -f -qq -e trace=openat -o "$trace" ruby -r/app/.railway/preload.rb -e '
  require "/app/config/environment"
  Rails.application.eager_load!
  Rails.application.reload_routes!
  I18n.t("x")
'

{
  grep -v ENOENT "$trace" | grep -oE '"/[^"]+"' | tr -d '"' | grep -vE '^/(proc|sys|dev|tmp)/|^/app/(app/assets/builds|public/assets)/'
  find app config lib public -path app/assets/builds -prune -o -path public/assets -prune -o -type f -printf '/app/%p\n'
} | awk '!seen[$0]++' | while read -r f; do
  if [[ -f $f ]]; then echo "$f"; fi
done >tmp/railway-boot-files.txt
wc -l tmp/railway-boot-files.txt
