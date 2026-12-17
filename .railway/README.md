# Railway PR previews

Every pull request into this branch gets its own Railway environment: HCB (dev mode, seeded data), Postgres, Redis,
and a sign-in gate. Everything sleeps after about 10 minutes without traffic and wakes on the next visit.

New PR environments inherit service settings from `preview-base`. Keep the app, Postgres, Redis and the
sign-in services in California (`us-west2`). Set the region explicitly in Railway when adding a service.
The workspace default can put it far from the app and add a cross-region round trip to each request.

## Who can get in

Sign-in is not in this repo. Each environment has two stock services, configured only through Railway variables, so a
pull request cannot change or remove them. `gate` is the only service with a public address; `oauth` and `app` are
reachable only over Railway's private network.

| Service | Source | Public address | Job |
| --- | --- | --- | --- |
| `gate` | `caddy:2.11.9-alpine` (Caddyfile in `CADDYFILE`) | `gate-<env>.up.railway.app` (base: `hcb-preview-main`) | Asks `oauth` who is signed in, then forwards to `app` |
| `oauth` | `quay.io/oauth2-proxy/oauth2-proxy:v7.15.6` | none | GitHub sign-in and the username check |
| `auth` | `caddy:2.11.9-alpine` (Caddyfile in `CADDYFILE`) | `hcb-preview-base.up.railway.app` | Relays GitHub's callback to the right gate |
| `app` | this repo, `.railway/Dockerfile` | none | Dev-mode HCB |

`gate` sends `/oauth2/*` to `oauth`, and checks every other request with `oauth`'s `/oauth2/auth` (Caddy
`forward_auth`) before forwarding it to `app` with the signed-in username in `X-Auth-Request-User`. Not signed in means
a redirect to `/oauth2/start`. `oauth` and `app` sleep with everything else; Caddy retries a sleeping upstream
for a few seconds, then answers with a "waking up" page that reloads itself until the preview is ready, so nobody waits
on a blank tab.

`oauth` settings (Railway variables):

- `OAUTH2_PROXY_PROVIDER=github`, `OAUTH2_PROXY_EMAIL_DOMAINS=*`. GitHub asks for email and read-only org access,
  because oauth2-proxy's GitHub login always lists the user's orgs; access is still decided only by the list below.
- `OAUTH2_PROXY_GITHUB_USERS` lists the GitHub usernames allowed in (exact case). With no org or team set, anyone
  else is refused.
- `OAUTH2_PROXY_COOKIE_SECRET=${{ secret(32) }}` (a different one in every environment), `OAUTH2_PROXY_COOKIE_EXPIRE=24h`,
  `OAUTH2_PROXY_COOKIE_SAMESITE=lax`
- `OAUTH2_PROXY_UPSTREAMS=static://202`, `OAUTH2_PROXY_SET_XAUTHREQUEST=true`, `OAUTH2_PROXY_REVERSE_PROXY=true`,
  `OAUTH2_PROXY_HTTP_ADDRESS=[::]:4180`
- `OAUTH2_PROXY_REDIRECT_URL=https://hcb-preview-base.up.railway.app/__auth/callback/${{RAILWAY_ENVIRONMENT_NAME}}`

The project uses Railway's focused PR environments, which only deploy services the PR touches and the services they
reference. `app` has `PREVIEW_GATE_HOST=${{gate.RAILWAY_PUBLIC_DOMAIN}}` and `PREVIEW_OAUTH_HOST=${{oauth.RAILWAY_PRIVATE_DOMAIN}}`
so every preview also brings up its gate and oauth; `auth` is only needed in the base environment and stays skipped.

A GitHub OAuth app allows one callback host, and each preview has its own host. The app's callback
`https://hcb-preview-base.up.railway.app/__auth/callback` has GitHub's wildcard matching turned on, so each preview asks
GitHub to come back to `.../__auth/callback/<environment>`, and the `auth` service redirects that request, unchanged, to
`https://gate-<environment>.up.railway.app/oauth2/callback`. That preview's oauth2-proxy then checks the state and its own
CSRF cookie, exchanges the code with its client secret, and checks the username. The relay only forwards to
`hcb-pr-<number>` gates and the base gate, and a code is useless without the client secret, which only `oauth` holds.

## What happens on a cold start

The image builds JS, CSS, the Sprockets manifest and Bootsnap caches. The Dockerfile also records the files Ruby
reads or maps during startup. For sources that Bootsnap only checks for freshness, it records the paths
separately so the startup script can warm their metadata without reading their contents.
A new deployment picks up code changes. Previews still use development settings with reloading disabled,
seeded data and local storage. Bundler loads Poppler during startup as in production, so the first PDF
doesn't have to load the library.

HCB excludes all visits in `config/initializers/ahoy.rb`. Ahoy checks for bots before applying that rule.
Previews use its known-bot list (version 1) to avoid compiling device and OS patterns on the first login.
The visitor cookies and exclusion rule stay in place. Removing the exclusion restores Ahoy's default check.
If the rule ever starts allowing some visits, revisit this setting so those visits use production's classification.

On each start, `run.sh` launches the private proxy and Rails while warming the disk cache in batches.
`server.rb` runs `prepare-db.sh` while Ruby loads gems. The script waits for Postgres and checks migration versions
in one connection. It runs `db:prepare` on a new database or `db:migrate` if the image contains a pending migration.
Only for the initial `db:prepare`, `schema.rb` wraps the existing `db/schema.rb` in one PostgreSQL transaction.
Pending migrations and seeds keep their usual transaction boundaries. As in production, migrations do not rewrite
the schema file. Rails waits for database setup before running initializers. A failed database job fails startup.

`proxy.py` shows a starting page while Puma boots. It requests `/users/auth` locally and marks `/__preview_ready`
ready after an HTTP 200. The gate can reuse its connection for readiness polls, pages and assets. The proxy also
blocks the web console, rewrites Rails' `localhost:5000` links and strips the gate's cookie. On the base preview it
serves `/__dashboard` via `dashboard.py`, which needs a sealed `RAILWAY_API_TOKEN` on the base app service.

## Measuring a wake

Start with the app asleep. Record when the gate first requests the app, the starting response, the first 204 from
`/__preview_ready`, a 200 from `/users/auth` and a successful fetch of the fingerprinted JS from that page. A public
redirect to GitHub measures the sign-in gate separately. The app is private and only receives signed-in traffic.

Filter app logs for `[railway]`. The timings start at the entry script, after Railway has started the VM.
The prefetch and schema messages show when each background task finishes. The gem time includes Ruby startup
and the preload step (Bundler, Bootsnap and Active Support). CPU times cover the Rails process through gem
loading. Schema wait counts only the time left after that work overlaps.
Rails initialization and `warm-up HTTP 200` are cumulative times. GC time is included. A new database also pays
for the initial schema and seeds. Compare several wakes in the same regions, and record which dependencies slept.

Run the startup checks with `bash .railway/test_prepare_db.sh` and `python3 -I .railway/test_proxy.py`.
