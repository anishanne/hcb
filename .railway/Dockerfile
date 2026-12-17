# Railway preview image: dev-mode HCB behind the allowlist proxy in .railway/proxy.py.
FROM ruby:4.0.10
RUN apt-get update -qq && apt-get install -y --no-install-recommends \
      postgresql-client poppler-utils libvips python3 strace \
      libpoppler-glib-dev libgirepository1.0-dev libcairo2-dev pkg-config \
    && curl -fsSL https://deb.nodesource.com/setup_24.x | bash - && apt-get install -y nodejs \
    && corepack enable && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV BUNDLE_PATH=/usr/local/bundle BUNDLE_JOBS=4 RAILS_ENV=development COREPACK_ENABLE_DOWNLOAD_PROMPT=0
COPY Gemfile Gemfile.lock .ruby-version ./
RUN bundle install
COPY package.json yarn.lock ./
RUN yarn install --frozen-lockfile --ignore-engines
COPY . .
RUN yarn build && yarn build:css
# Bootsnap cache baked into the image, so a container waking from sleep boots Rails faster.
RUN bundle exec bootsnap precompile --gemfile app/ lib/ config/
# Match runtime settings so Bootsnap sees the same dependencies when tracing the boot.
ENV EXCLUDE_PRY=true
RUN ruby -r/app/.railway/preload.rb .railway/cache_assets.rb && rm -rf tmp/cache/assets
# List the files a Rails boot and a first page open (gems, app code, routes, translations, views). A VM waking from
# sleep has a cold disk and Ruby reads these ~18k files one at a time; run.sh reads them in parallel first, skipping
# compiled bundles and source maps that Rails now serves directly from public/assets. Best effort: no list, no prefetch.
RUN (RUBYOPT="-rbundler/setup -r/app/.railway/preload.rb" strace -f -qq -e trace=openat -o /tmp/boot.trace \
      ruby -e 'require "/app/config/environment"; Rails.application.eager_load!; Rails.application.reload_routes!; I18n.t("x")' \
    && { grep -v ENOENT /tmp/boot.trace | grep -oE '"/[^"]+"' | tr -d '"' | grep -vE '^/(proc|sys|dev|tmp)/'; find app config lib public -path app/assets/builds -prune -o -path public/assets -prune -o -type f -printf '/app/%p\n'; } | awk '!seen[$0]++' \
    | while read -r f; do if [ -f "$f" ]; then echo "$f"; fi; done > tmp/railway-boot-files.txt; wc -l tmp/railway-boot-files.txt) \
    || echo "boot file list failed; wakes will skip the prefetch"; rm -f /tmp/boot.trace
CMD ["/app/.railway/run.sh"]
