# Front for a dev-mode HCB preview. Every request needs GitHub sign-in by a username on PREVIEW_ALLOWED_USERS
# (checked on the base preview); once signed in, everything is passed through to Rails except the web console.
# Also serves the "starting up" page while Rails boots, and the preview dashboard on the base preview.
import base64, hashlib, hmac, html, http.client, json, os, re, secrets, sys, time, urllib.parse, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python -I, which leaves this dir off the path
import dashboard

UPSTREAM = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
# Rails thinks it lives at http://localhost:5000; strip that origin (plain or URL-encoded, e.g. in return_to) so links stay relative
ORIGINS = [o for scheme in ("http", "https") for b in [f"{scheme}://localhost:{UPSTREAM}"] for o in (b, urllib.parse.quote(b, safe=""))]
BOOTED = time.time()  # the proxy starts with the container, so this is when the wake began
# Sign-in: every preview sends visitors to AUTH_HOST (the base preview), which runs the GitHub OAuth dance
# (GitHub OAuth apps allow one callback host) and hands back a short-lived signed ticket.
ENV = {k: os.environ.get(k, "") for k in ("PREVIEW_AUTH_SECRET", "AUTH_HOST", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET")}
NEEDED = ("PREVIEW_AUTH_SECRET", "AUTH_HOST")  # every preview; the GitHub client id/secret only matter on AUTH_HOST
# Comma-separated GitHub usernames allowed into previews. Read on AUTH_HOST only; empty lets nobody in.
ALLOWED = {u.strip().lower() for u in os.environ.get("PREVIEW_ALLOWED_USERS", "").split(",") if u.strip()}
GH_WEB, GH_API = "https://github.com", "https://api.github.com"
# A day, so taking someone off the list locks them out within a day (rotate PREVIEW_AUTH_SECRET to do it at once).
COOKIE, NONCE, DAY = "hcb_preview", "hcb_preview_nonce", 86400
PREVIEW_HOST = re.compile(r"app-hcb-pr-\d+\.up\.railway\.app")  # Railway's PR environment domains

def sign(msg, ttl):
    body = base64.urlsafe_b64encode(json.dumps([msg, int(time.time()) + ttl]).encode()).decode()
    return body + "." + hmac.new(ENV["PREVIEW_AUTH_SECRET"].encode(), body.encode(), hashlib.sha256).hexdigest()

def verify(token):
    body, _, sig = (token or "").partition(".")
    good = hmac.new(ENV["PREVIEW_AUTH_SECRET"].encode(), body.encode(), hashlib.sha256).hexdigest()
    if not ENV["PREVIEW_AUTH_SECRET"] or not hmac.compare_digest(sig, good): return None
    msg, exp = json.loads(base64.urlsafe_b64decode(body))
    return msg if exp > time.time() else None

def allowed(url):  # only bounce back to our own previews, never an open redirect
    u = urllib.parse.urlsplit(url or "")
    return u.scheme == "https" and (u.hostname == ENV["AUTH_HOST"] or bool(PREVIEW_HOST.fullmatch(u.hostname or ""))) and not u.port

def may_open(login, host):
    # The one place access is decided. Cookies and tickets are bound to a host, so per-preview grants can slot in here later.
    return login.lower() in ALLOWED

def github(url, token=None, data=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None,
                                 headers={"Accept": "application/json", "User-Agent": "hcb-preview",
                                          **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return json.load(r)
    except urllib.error.HTTPError: return {}

NOT_ALLOWED = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>No access</title>
<body style="font:16px system-ui;display:grid;place-items:center;height:90vh;margin:0;text-align:center;padding:16px">
<div><p>The GitHub account <b>{login}</b> doesn't have access to HCB previews.</p>
<p><small>Ask someone who runs the previews to add your GitHub username to the access list.</small></p></div>"""
STARTING = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="refresh" content="3"><title>Starting up</title>
<style>body{font:16px system-ui;display:grid;place-items:center;height:90vh;margin:0;text-align:center;color:#333}
@media(prefers-color-scheme:dark){body{background:#17171d;color:#ddd}}
.s{width:36px;height:36px;margin:0 auto 20px;border:4px solid #8884;border-top-color:#ec3750;border-radius:50%;animation:r .8s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}p{margin:6px}small{opacity:.7}</style>
<body><div><div class="s" role="status" aria-label="Loading"></div>
<p>This preview was asleep and is starting up.</p>
<p><small><span id="t">{n}</span>s so far. It usually takes about 10 seconds.</small></p></div>
<script>let t={n};setInterval(()=>{document.getElementById("t").textContent=++t},1000)</script>"""

class H(BaseHTTPRequestHandler):
    def _go(self, body=True):
        path = self.path.split("?")[0]
        if path == "/__health": return self._health()  # Railway's deploy healthcheck can't sign in
        if path.startswith("/__auth/"): return self._auth(path)
        user = self._authorized()
        if not user: return
        if "/__web_console" in path or ".." in path:  # the dev-mode web console runs code on the server
            return self._status(404)
        if path.startswith("/__dashboard") and self.headers.get("Host") == ENV["AUTH_HOST"]:
            return dashboard.handle(self, path, user)
        length = int(self.headers.get("Content-Length") or 0)
        payload = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ("host", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
                                     "x-forwarded-ssl", "x-forwarded-port", "x-real-ip", "connection", "authorization")}
        headers["Host"] = f"localhost:{UPSTREAM}"
        if "Origin" in headers: headers["Origin"] = f"http://localhost:{UPSTREAM}"
        if "Referer" in headers: headers["Referer"] = f"http://localhost:{UPSTREAM}/"
        c = http.client.HTTPConnection("127.0.0.1", UPSTREAM, timeout=120)
        try:
            c.request(self.command, self.path, body=payload, headers=headers)
        except ConnectionRefusedError:  # Rails is still booting (fresh deploy or waking from sleep)
            return self._starting(body)
        r = c.getresponse()
        data = r.read()
        if "text/html" in (r.getheader("Content-Type") or ""):  # make Rails' absolute localhost URLs relative
            for o in ORIGINS: data = data.replace(o.encode(), b"")
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() in ("transfer-encoding", "connection", "content-length"): continue
            if k.lower() == "location":
                for o in ORIGINS: v = v.replace(o, "")
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if body: self.wfile.write(data)
    def _query(self):
        return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
    def _cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name: return v
    def _redirect(self, url, cookie=None):
        self.send_response(302); self.send_header("Location", url); self.send_header("Cache-Control", "no-store")
        if cookie: self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0"); self.end_headers()
    def _html(self, code, page):
        page = page.encode(); self.send_response(code); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page))); self.end_headers(); self.wfile.write(page)
    def _authorized(self):
        # Signed cookie set after GitHub sign-in. Fails closed if the auth settings are missing.
        if not all(ENV[k] for k in NEEDED): self._status(503); return False
        c = verify(self._cookie(COOKIE))
        if c and c[1] == self.headers.get("Host"): return c[0]  # cookie names the preview it was issued for
        if self.command in ("GET", "HEAD"):
            here = f"https://{self.headers.get('Host', '')}{self.path}"
            self._redirect(f"https://{ENV['AUTH_HOST']}/__auth/start?next=" + urllib.parse.quote(here, safe=""))
        else: self._status(401)
        return False
    def _auth(self, path):
        if not all(ENV[k] for k in NEEDED): return self._status(503)
        q = self._query()
        if path in ("/__auth/start", "/__auth/callback") and not (ENV["GITHUB_CLIENT_ID"] and ENV["GITHUB_CLIENT_SECRET"]):
            return self._status(503)
        if path == "/__auth/start":  # on AUTH_HOST
            if not allowed(q.get("next")): return self._status(400)
            nonce = secrets.token_urlsafe(16)
            url = f"{GH_WEB}/login/oauth/authorize?" + urllib.parse.urlencode({
                "client_id": ENV["GITHUB_CLIENT_ID"], "scope": "", "state": sign([q["next"], nonce], 600),
                "redirect_uri": f"https://{ENV['AUTH_HOST']}/__auth/callback"})
            return self._redirect(url, f"{NONCE}={nonce}; Path=/__auth/; Max-Age=600; HttpOnly; Secure; SameSite=Lax")
        if path == "/__auth/callback":  # on AUTH_HOST, back from GitHub
            state = verify(q.get("state"))
            if not state or not hmac.compare_digest(state[1], self._cookie(NONCE) or ""): return self._status(400)
            token = github(f"{GH_WEB}/login/oauth/access_token", data={
                "client_id": ENV["GITHUB_CLIENT_ID"], "client_secret": ENV["GITHUB_CLIENT_SECRET"], "code": q.get("code", "")}).get("access_token")
            login = (github(f"{GH_API}/user", token) if token else {}).get("login")
            if not login: return self._status(400)
            u = urllib.parse.urlsplit(state[0])
            if not may_open(login, u.hostname):
                print("[denied]", login, u.hostname, flush=True)
                return self._html(403, NOT_ALLOWED.format(login=html.escape(login)))
            print("[signin]", login, u.hostname, flush=True)  # read back by the dashboard
            ticket = sign([login, u.hostname], 60)
            return self._redirect(f"https://{u.hostname}/__auth/finish?" + urllib.parse.urlencode(
                {"t": ticket, "next": (u.path or "/") + ("?" + u.query if u.query else "")}))
        if path == "/__auth/finish":  # on the preview itself, so the cookie lands on its host
            t, nxt = verify(q.get("t")), q.get("next", "/")
            if not t or t[1] != self.headers.get("Host"): return self._status(400)  # a ticket only works on the preview it was made for
            if not nxt.startswith("/") or nxt.startswith("//"): nxt = "/"
            return self._redirect(nxt, f"{COOKIE}={sign(t, DAY)}; Path=/; Max-Age={DAY}; HttpOnly; Secure; SameSite=Lax")
        self._status(404)
    def _starting(self, body=True):
        n = int(time.time() - BOOTED)
        page = STARTING.replace("{n}", str(n)).encode()
        self.send_response(503); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Retry-After", "5"); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(page))); self.end_headers()
        if body: self.wfile.write(page)
    def _health(self):
        try:
            c = http.client.HTTPConnection("127.0.0.1", UPSTREAM, timeout=60)
            c.request("HEAD", "/", headers={"Host": f"localhost:{UPSTREAM}"}); code = 200 if c.getresponse().status < 500 else 503
        except OSError: code = 503
        self._status(code)
    def _status(self, code):
        self.send_response(code); self.send_header("Content-Length", "0"); self.end_headers()
    def do_GET(self): self._go()
    def do_HEAD(self): self._go(False)
    def do_POST(self): self._go()
    def do_PUT(self): self._go()
    def do_PATCH(self): self._go()
    def do_DELETE(self): self._go()
    def log_message(self, *a): pass

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), H).serve_forever()
