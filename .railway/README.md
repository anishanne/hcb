# Railway PR previews

Every pull request into this branch gets its own Railway environment: HCB (dev mode, seeded data), Postgres, Redis,
and a sign-in gate. Everything sleeps after about 10 minutes without traffic and wakes on the next visit.

## Who can get in

Sign-in is not in this repo. Each environment has a `gate` service running the stock
[oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) image, configured only through Railway variables, so a
pull request cannot change or remove it. It is the only service with a public address; `app` is reachable only over
Railway's private network (`app.railway.internal:8080`).

| Service | Source | Public address | Job |
| --- | --- | --- | --- |
| `gate` | `quay.io/oauth2-proxy/oauth2-proxy:v7.15.6` | `gate-<env>.up.railway.app` (base: `hcb-preview-main`) | GitHub sign-in, forwards to `app` |
| `auth` | `caddy:2.11.9-alpine` | `hcb-preview-base.up.railway.app` | Relays GitHub's callback to the right gate |
| `app` | this repo, `.railway/Dockerfile` | none | Dev-mode HCB |

Gate settings (Railway variables on `gate`):

- `OAUTH2_PROXY_PROVIDER=github`, `OAUTH2_PROXY_EMAIL_DOMAINS=*`
- `OAUTH2_PROXY_GITHUB_USERS` lists the GitHub usernames allowed in (exact case). With no org or team set, anyone
  else is refused.
- `OAUTH2_PROXY_COOKIE_SECRET=${{ secret(32) }}`, `OAUTH2_PROXY_COOKIE_EXPIRE=24h`, `OAUTH2_PROXY_COOKIE_SAMESITE=lax`
- `OAUTH2_PROXY_UPSTREAMS=http://app.railway.internal:8080`
- `OAUTH2_PROXY_REDIRECT_URL=https://hcb-preview-base.up.railway.app/__auth/callback/${{RAILWAY_ENVIRONMENT_NAME}}`

The project uses Railway's focused PR environments, which only deploy services the PR touches and the services they
reference. `app` has `PREVIEW_GATE_HOST=${{gate.RAILWAY_PUBLIC_DOMAIN}}` so every preview also brings up its gate; `auth`
is only needed in the base environment and stays skipped in PR previews.

A GitHub OAuth app allows one callback host, and each preview has its own host. GitHub accepts any path under the
registered callback (`https://hcb-preview-base.up.railway.app/__auth/callback`), so each gate asks GitHub to come back to
`.../__auth/callback/<environment>`, and the `auth` service (a Caddyfile in its `CADDYFILE` variable) redirects that
request, unchanged, to `https://gate-<environment>.up.railway.app/oauth2/callback`. The gate then checks the state and
its own CSRF cookie, exchanges the code with its client secret, and checks the username. The relay only forwards to
`hcb-pr-<number>` gates and the base gate, and a code is useless without the client secret, which only gates hold.

## What is in this folder

- `Dockerfile`, `run.sh`: build and start dev-mode HCB. `run.sh` loads the schema and seeds on an empty database and
  runs `db:migrate` when a push adds migrations.
- `proxy.py`: dev-server plumbing in front of Rails, no sign-in. Shows a "starting up" page while Rails boots, blocks the
  web console, rewrites Rails' `localhost:5000` links, strips the gate's cookie before Rails, and serves the dashboard on
  the base preview.
- `dashboard.py`: `/__dashboard` on the base preview. Needs a sealed `RAILWAY_API_TOKEN` (workspace token) on `app` in
  the base environment.
- `test_proxy.py`: `python3 -I .railway/test_proxy.py`
