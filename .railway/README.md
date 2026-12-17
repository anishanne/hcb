# Railway PR previews

Every pull request into this branch gets its own Railway environment: HCB (dev mode, seeded data), Postgres, Redis,
and a sign-in gate. Everything sleeps after about 10 minutes without traffic and wakes on the next visit.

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

## What is in this folder

- `Dockerfile`, `run.sh`: build and start dev-mode HCB. `run.sh` loads the schema and seeds on an empty database and
  runs `db:migrate` when a push adds migrations. The image builds the Sprockets manifest with
  `cache_assets.rb` so the first visitor skips asset compilation. Source changes take effect on redeploy.
  Look for `[railway] warm-up HTTP 200` in app logs for elapsed time since the startup script began.
- `proxy.py`: dev-server plumbing in front of Rails, no sign-in. Shows a "starting up" page while Rails boots, blocks the
  web console, rewrites Rails' `localhost:5000` links, strips the gate's cookie before Rails, and serves the dashboard on
  the base preview.
- `dashboard.py`: `/__dashboard` on the base preview. Needs a sealed `RAILWAY_API_TOKEN` (workspace token) on `app` in
  the base environment.
- `test_proxy.py`: `python3 -I .railway/test_proxy.py`
