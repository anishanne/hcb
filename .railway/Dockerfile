# Railway preview image: dev-mode HCB behind the allowlist proxy in .railway/proxy.py.
FROM ruby:4.0.10
RUN apt-get update -qq && apt-get install -y --no-install-recommends \
      postgresql-client poppler-utils libvips python3 \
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
CMD ["/app/.railway/run.sh"]
