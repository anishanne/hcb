#!/usr/bin/env bash
# On a cold VM, prefetch the files the app actually reads. Bootsnap opens
# source files to check them even when it reads only the compiled copy.
set -euo pipefail
trace=$(mktemp)
trap 'rm -f "$trace"' EXIT
strace -f -qq -y -s 0 -e trace=read,pread64,mmap -o "$trace" ruby -r/app/.railway/preload.rb -e '
  require "/app/config/environment"
  Rails.application.reload_routes!
  I18n.t("x")
'

{
  # -y annotates each file descriptor with its absolute path in angle brackets.
  grep -oE '</[^>]+>' "$trace" | tr -d '<>' | grep -vE '^/(proc|sys|dev|tmp)/|^/app/(app/assets/builds|public/assets)/'
  # The build has no database, so include the first login's templates separately.
  find app/views/{application,layouts,logins} app/assets/images/icons -type f -printf '/app/%p\n'
} | awk '!seen[$0]++' | while read -r f; do
  if [[ -f $f ]]; then echo "$f"; fi
done >tmp/railway-boot-files.txt
wc -l tmp/railway-boot-files.txt
