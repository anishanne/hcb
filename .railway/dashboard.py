# Preview dashboard at /__dashboard on the base preview, behind its gate (GitHub sign-in).
# Shows every preview environment, whether it is awake (billing for compute) or asleep, what it has
# cost this month, who signed in to it, and a button to put it to sleep now.
# Needs RAILWAY_API_TOKEN: a Railway workspace token. Set it sealed, so PR environments don't copy it.
import html, json, os, re, socket, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://backboard.railway.com/graphql/v2"
TOKEN = os.environ.get("RAILWAY_API_TOKEN", "")
PROJECT, BASE_ENV = os.environ.get("RAILWAY_PROJECT_ID", ""), os.environ.get("RAILWAY_ENVIRONMENT_ID", "")
REPO = f"{os.environ.get('RAILWAY_GIT_REPO_OWNER', '')}/{os.environ.get('RAILWAY_GIT_REPO_NAME', '')}"
# Railway container prices per unit (docs.railway.com/pricing/plans): vCPU-minute, GB-minute, GB-minute, GB
PRICE = {"CPU_USAGE": 0.000463, "MEMORY_USAGE_GB": 0.000231, "DISK_USAGE_GB": 0.000003472222222, "NETWORK_TX_GB": 0.05}
AWAKE, ASLEEP = {"SUCCESS"}, {"SLEEPING"}
BUSY = {"BUILDING", "DEPLOYING", "INITIALIZING", "QUEUED", "WAITING"}
_cache = {"at": 0, "data": None}

def gql(query, variables=None):
    req = urllib.request.Request(API, data=json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json",
                                          "User-Agent": "hcb-preview-dashboard"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: out = json.load(r)
    except urllib.error.HTTPError as e: out = json.loads(e.read() or b"{}") or {"errors": [{"message": f"HTTP {e.code}"}]}
    if out.get("errors"): raise RuntimeError(f"{out['errors'][0].get('message', 'Railway API error')} ({'.'.join(map(str, out['errors'][0].get('path') or []))})")
    return out["data"]

def money(v): return "n/a" if v is None else f"${v:.2f}"

def cost(rows, key):
    return sum(PRICE.get(r["measurement"], 0) * (r.get(key) or 0) for r in rows)

def load():
    if time.time() - _cache["at"] < 15: return _cache["data"]
    month = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    d = gql("""query($p: String!) {
      project(id: $p) { environments { edges { node { id name createdAt serviceInstances { edges { node {
        serviceId serviceName domains { serviceDomains { domain } } latestDeployment { id status createdAt meta } } } } } } } }
    }""", {"p": PROJECT})
    m = "measurements: [CPU_USAGE, MEMORY_USAGE_GB, DISK_USAGE_GB, NETWORK_TX_GB]"
    edges = d["project"]["environments"]["edges"]
    def safe(label, fn, default):
        try: return fn()
        except Exception as err: print(f"[dashboard] {label}:", err, flush=True); return default
    def usage():  # asked separately: the usage queries sometimes answer "Not Authorized" when asked together
        return gql(f"""query($p: String!, $s: DateTime!) {{ usage(projectId: $p, {m}, groupBy: [ENVIRONMENT_ID],
            startDate: $s, includeDeleted: true) {{ measurement value tags {{ environmentId }} }} }}""", {"p": PROJECT, "s": month.isoformat()})["usage"]
    def estimate():
        return gql(f"query($p: String!) {{ estimatedUsage(projectId: $p, {m}) {{ measurement estimatedValue }} }}", {"p": PROJECT})["estimatedUsage"]
    def logs(env):  # each preview's oauth2-proxy logs its own sign-ins
        return gql("query($e: String!) { environmentLogs(environmentId: $e, filter: \"AuthSuccess\", beforeLimit: 100) { timestamp message } }",
                   {"e": env["node"]["id"]})["environmentLogs"]
    def access():
        base = next((e for e in edges if e["node"]["id"] == BASE_ENV), None)
        svc = next((s["node"]["serviceId"] for name in ("oauth", "gate") for s in (base or {"node": {"serviceInstances": {"edges": []}}})["node"]["serviceInstances"]["edges"]
                    if s["node"]["serviceName"] == name), None)
        if not svc: return []
        v = gql("query($p: String!, $e: String!, $s: String!) { variables(projectId: $p, environmentId: $e, serviceId: $s) }",
                {"p": PROJECT, "e": BASE_ENV, "s": svc})["variables"]
        return v.get("OAUTH2_PROXY_GITHUB_USERS", "").split(",")
    with ThreadPoolExecutor(max_workers=8) as pool:  # all independent, so ask Railway at once instead of one by one
        f_usage, f_est, f_access = pool.submit(safe, "usage", usage, None), pool.submit(safe, "estimate", estimate, None), pool.submit(safe, "access list", access, [])
        f_logs = [(e, pool.submit(safe, "logs", lambda e=e: logs(e), [])) for e in edges]
        d["usage"], d["estimatedUsage"], allowed = f_usage.result(), f_est.result(), f_access.result()
        signins = []
        for e, f in f_logs:
            for l in f.result():
                mm = re.search(r"\buser:(\S+)", l["message"])
                if mm: signins.append({"login": mm[1], "env": e["node"]["name"], "at": l["timestamp"]})
    signins.sort(key=lambda x: x["at"])
    envs = []
    for e in d["project"]["environments"]["edges"]:
        e = e["node"]; svcs = {s["node"]["serviceName"]: s["node"] for s in e["serviceInstances"]["edges"]}
        app, gate = svcs.get("app") or {}, svcs.get("gate") or {}
        dep = app.get("latestDeployment") or {}
        domains = [x["domain"] for x in (gate.get("domains") or {}).get("serviceDomains", [])]  # the gate is the only public way in
        host = domains[0] if domains else ""
        pr = re.search(r"pr-(\d+)$", e["name"])
        envs.append({
            "id": e["id"], "name": e["name"], "pr": int(pr[1]) if pr else None, "host": host,
            "branch": (dep.get("meta") or {}).get("branch", ""), "commit": (dep.get("meta") or {}).get("commitMessage", ""),
            "deployed": dep.get("createdAt", ""),
            "services": {n: ((s.get("latestDeployment") or {}).get("status", "NONE"), (s.get("latestDeployment") or {}).get("id"))
                         for n, s in sorted(svcs.items())},
            "cost": cost([u for u in d["usage"] if u["tags"]["environmentId"] == e["id"]], "value") if d["usage"] is not None else None,
            "users": sorted({s["login"] for s in signins if s["env"] == e["name"]}),
        })
    envs.sort(key=lambda x: (x["pr"] is not None, -(x["pr"] or 0)))
    data = {"envs": envs, "signins": signins[::-1][:50], "month": month, "allowed": sorted({u.strip() for u in allowed if u.strip()}, key=str.lower),
            "spent": cost(d["usage"], "value") if d["usage"] is not None else None,
            "projected": cost(d["estimatedUsage"], "estimatedValue") if d["estimatedUsage"] is not None else None}
    _cache.update(at=time.time(), data=data)
    return data

def ago(ts):
    if not ts: return ""
    s = int(time.time() - datetime.fromisoformat(ts[:19]).replace(tzinfo=timezone.utc).timestamp())
    for unit, n in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= n: return f"{s // n}{unit} ago"
    return "just now"

def chip(name, status):
    kind = "awake" if status in AWAKE else "asleep" if status in ASLEEP else "busy" if status in BUSY else "bad"
    label = {"awake": "awake", "asleep": "asleep", "busy": status.lower(), "bad": status.lower()}[kind]
    return f'<span class="chip {kind}" title="{html.escape(name)}: {html.escape(status)}">{html.escape(name)} · {label}</span>'

PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HCB previews</title>
<style>
:root{--bg:#fff;--fg:#1f2d3d;--muted:#6b7785;--line:#e3e6ea;--card:#f7f8fa;--red:#ec3750;--green:#1f9d55;--amber:#b7791f;--gray:#8492a6}
@media(prefers-color-scheme:dark){:root{--bg:#17171d;--fg:#e8eaee;--muted:#9aa4b2;--line:#2c2f36;--card:#202028}}
body{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0;padding:24px 16px}
main{max-width:1100px;margin:0 auto}h1{font-size:22px;margin:0 0 4px}a{color:var(--red)}
.muted{color:var(--muted)}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:20px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.stat b{display:block;font-size:22px}
.wrap{overflow-x:auto}table{width:100%;border-collapse:collapse;min-width:760px}th,td{text-align:left;padding:9px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:600}.chip{display:inline-block;border-radius:99px;padding:1px 8px;font-size:12px;margin:0 4px 4px 0;border:1px solid}
.awake{color:var(--green);border-color:var(--green)}.asleep{color:var(--gray);border-color:var(--gray)}.busy{color:var(--amber);border-color:var(--amber)}.bad{color:var(--red);border-color:var(--red)}
button{font:inherit;padding:4px 10px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
.small{font-size:12px}h2{font-size:16px;margin:28px 0 8px}.note{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.loading{display:flex;align-items:center;gap:12px;margin:40px 0;color:var(--muted)}.spin{width:22px;height:22px;border:3px solid #8884;border-top-color:var(--red);border-radius:50%;animation:r .8s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}
</style><main>
<h1>HCB previews</h1><div class="muted">Signed in as %USER% · updates every 20 seconds · Railway project data, prices from Railway's container rates</div>
%BODY%</main>"""

def page(user, body): return PAGE.replace("%USER%", html.escape(user)).replace("%BODY%", body)

# The page shows right away with a spinner, then fills itself in from /__dashboard/body (and again every 20 seconds),
# so nobody stares at a blank tab while the Railway API answers.
SHELL = """<div id="body"><div class="loading" role="status"><div class="spin"></div>Loading previews from Railway…</div></div>
<noscript><p><a href="/__dashboard/body">Show the dashboard without JavaScript</a></p></noscript>
<script>
async function fill(){try{const r=await fetch("/__dashboard/body",{cache:"no-store"});if(r.ok)document.getElementById("body").innerHTML=await r.text()}catch(e){}}
fill();setInterval(fill,20000)
</script>"""

def render_body():
    if not TOKEN:
        return ('<p class="note">Add a Railway workspace token as a <b>sealed</b> '
                           '<code>RAILWAY_API_TOKEN</code> variable on the app service in this environment to turn the dashboard on.</p>')
    try: d = load()
    except Exception as e:
        return f'<p class="note">Couldn\'t reach the Railway API: {html.escape(str(e))}</p>'
    prs = [e for e in d["envs"] if e["pr"]]
    awake = [e for e in d["envs"] if any(s in AWAKE for s, _ in e["services"].values())]
    stats = [("Open PR previews", len(prs)), ("Awake now (billing compute)", len(awake)),
             (f"Spent since {d['month']:%b} 1", money(d["spent"])), ("Projected this billing period", money(d["projected"]))]
    out = ['<div class="stats">' + "".join(f'<div class="stat"><b>{v}</b><span class="muted">{k}</span></div>' for k, v in stats) + "</div>",
           '<p class="muted small">Asleep previews only pay for disk (about $0.03 a month each). The Pro plan fee is $20 a month and includes $20 of usage.</p>',
           '<div class="wrap"><table><tr><th>Preview</th><th>Status</th><th>Last deploy</th><th>Cost this month</th><th>Signed in</th><th></th></tr>']
    for e in d["envs"]:
        title = (f'<a href="https://github.com/{REPO}/pull/{e["pr"]}">#{e["pr"]}</a>' if e["pr"] else "<b>base</b>")
        title += f' <span class="muted">{html.escape(e["branch"])}</span><div class="small muted">{html.escape(e["commit"][:70])}</div>'
        chips = "".join(chip(n, s) for n, (s, _) in e["services"].items() if s != "NONE")  # never deployed here, e.g. auth in PR previews
        users = ", ".join(html.escape(u) for u in e["users"]) or '<span class="muted">nobody yet</span>'
        actions = f'<a href="https://{html.escape(e["host"])}/">Open</a>' if e["host"] else ""
        if any(s in AWAKE for s, _ in e["services"].values()):
            actions += (f' <form method="post" action="/__dashboard/sleep" style="display:inline">'
                        f'<input type="hidden" name="env" value="{html.escape(e["id"])}"><button>Sleep now</button></form>')
        out.append(f'<tr><td>{title}</td><td>{chips}</td><td class="small">{ago(e["deployed"])}</td>'
                   f'<td>{money(e["cost"])}</td><td class="small">{users}</td><td>{actions}</td></tr>')
    allowed = d["allowed"]
    out.append('</table></div><h2>Who can get in</h2><p>' + (", ".join(html.escape(u) for u in allowed) or "Nobody yet.") +
               '<br><span class="muted small">GitHub usernames in <code>OAUTH2_PROXY_GITHUB_USERS</code> on the oauth service (exact case). New previews copy the base list; '
               'existing ones keep theirs until updated. '
               'Everyone on the list can open every preview for now.</span></p><h2>Recent sign-ins</h2>')
    if d["signins"]:
        out.append('<div class="wrap"><table><tr><th>Who</th><th>Preview</th><th>When</th></tr>' + "".join(
            f'<tr><td>{html.escape(s["login"])}</td><td>{html.escape(s["env"])}</td><td class="small">{ago(s["at"])}</td></tr>'
            for s in d["signins"]) + "</table></div>")
    else: out.append('<p class="muted">No sign-ins yet.</p>')
    return "".join(out)

def sleep_env(env_id):
    d = load()
    env = next((e for e in d["envs"] if e["id"] == env_id), None)  # only environments of this project
    if not env: return False
    for status, dep in env["services"].values():
        if status in AWAKE and dep: gql("mutation($id: String!) { deploymentSleep(id: $id) }", {"id": dep})
    _cache["at"] = 0
    return True


class Dashboard(BaseHTTPRequestHandler):
    """Private base-only listener. Caddy authenticates every dashboard request."""
    timeout = 30

    def do_GET(self):
        user = self.headers.get("X-Auth-Request-User")
        if not user:
            return self.send_error(403)
        path = self.path.partition("?")[0]
        if path == "/__dashboard":
            body = page(user, SHELL).encode()
        elif path == "/__dashboard/body":
            body = render_body().encode()
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_GET

    def do_POST(self):
        if self.path != "/__dashboard/sleep" or not TOKEN:
            return self.send_error(404)
        if not self.headers.get("X-Auth-Request-User") or self.headers.get("Origin") != "https://" + os.environ["PREVIEW_GATE_HOST"]:
            return self.send_error(403)
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,4}", length) or self.headers.get_content_type() != "application/x-www-form-urlencoded":
            return self.send_error(400)
        form = urllib.parse.parse_qs(self.rfile.read(int(length)).decode(errors="replace"))
        if len(form.get("env", [])) != 1:
            return self.send_error(400)
        try:
            sleep_env(form["env"][0])
        except Exception as e:
            print("[dashboard] sleep failed:", e, flush=True)
        self.send_response(303)
        self.send_header("Location", "/__dashboard")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class DashboardServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6


if __name__ == "__main__":
    if os.environ.get("RAILWAY_ENVIRONMENT_NAME") != "preview-base":
        raise SystemExit("The dashboard only runs on preview-base")
    DashboardServer(("::", 4041), Dashboard).serve_forever()
