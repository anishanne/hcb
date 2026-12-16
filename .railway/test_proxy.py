# Self-check for the sign-in wall: python3 -I .railway/test_proxy.py
import http.client, json, os, sys, threading, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
os.environ.update(PREVIEW_AUTH_SECRET="s3cret", AUTH_HOST="auth.test", GITHUB_CLIENT_ID="cid", GITHUB_CLIENT_SECRET="csec", PREVIEW_ALLOWED_USERS=" Orpheus, heidi ")
sys.argv = ["proxy", "0", "1"]  # upstream port 1: nothing listens, so authorized requests get the starting page
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proxy

USERS = {"good": {"login": "orpheus"}, "stranger": {"login": "mallory"}}  # token -> GET /user
class FakeGitHub(BaseHTTPRequestHandler):
    def do_POST(self):  # token exchange: the code doubles as the token
        code = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())["code"][0]
        self._json({"access_token": code})
    def do_GET(self):
        tok = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if tok in USERS and self.path == "/user": self._json(USERS[tok])
        else: self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()
    def _json(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass

def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s.server_port
gh = serve(FakeGitHub)
proxy.GH_WEB = proxy.GH_API = f"http://127.0.0.1:{gh}"
port = serve(proxy.H)

def req(path, host="app-hcb-pr-5.up.railway.app", method="GET", cookie=None):
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.request(method, path, headers={"Host": host, **({"Cookie": cookie} if cookie else {})})
    r = c.getresponse(); r.read(); return r

def sign_in(code, nxt="https://app-hcb-pr-5.up.railway.app/foo?x=1"):
    r = req("/__auth/start?next=" + urllib.parse.quote(nxt, safe=""), host="auth.test")
    if r.status != 302: return r
    nonce = r.getheader("Set-Cookie").split(";")[0]
    state = urllib.parse.parse_qs(urllib.parse.urlsplit(r.getheader("Location")).query)["state"][0]
    return req(f"/__auth/callback?code={code}&state={urllib.parse.quote(state)}", host="auth.test", cookie=nonce)

# no cookie: GET goes to sign-in, everything else is refused
r = req("/foo?x=1"); assert r.status == 302 and r.getheader("Location").startswith("https://auth.test/__auth/start?next=https%3A%2F%2Fapp-hcb-pr-5"), r.getheader("Location")
assert req("/", method="POST").status == 401 and req("/", method="DELETE").status == 401
assert req("/__health").status == 503  # no auth needed, Rails is down
# open redirects are refused
for bad in ("https://evil.com/", "http://app-hcb-pr-5.up.railway.app/", "https://app-hcb-pr-5.up.railway.app.evil.com/", "https://x.up.railway.app/"):
    assert sign_in("good", bad).status == 400, bad
# only usernames on the list (any case) get in; a bad GitHub code gets nowhere
assert sign_in("stranger").status == 403 and sign_in("nobody").status == 400
# callback without the nonce cookie (login CSRF) is refused
r = req("/__auth/start?next=" + urllib.parse.quote("https://app-hcb-pr-5.up.railway.app/", safe=""), host="auth.test")
state = urllib.parse.parse_qs(urllib.parse.urlsplit(r.getheader("Location")).query)["state"][0]
assert req(f"/__auth/callback?code=good&state={urllib.parse.quote(state)}", host="auth.test").status == 400
# listed user: back to the preview, cookie set there, original path kept
r = sign_in("good"); loc = urllib.parse.urlsplit(r.getheader("Location"))
assert r.status == 302 and loc.hostname == "app-hcb-pr-5.up.railway.app" and loc.path == "/__auth/finish"
r = req(f"{loc.path}?{loc.query}"); assert r.status == 302 and r.getheader("Location") == "/foo?x=1"
cookie = r.getheader("Set-Cookie").split(";")[0]
assert "HttpOnly" in r.getheader("Set-Cookie") and "Secure" in r.getheader("Set-Cookie")
assert req("/", cookie=cookie).status == 503  # through the wall, Rails starting page
assert req("/", cookie=cookie[:-1] + ("1" if cookie[-1] == "0" else "0")).status == 302  # tampered cookie
assert req("/__auth/finish?t=junk.sig&next=/").status == 400
r = req(f"/__auth/finish?{loc.query.replace('next=%2Ffoo%3Fx%3D1', 'next=%2F%2Fevil.com')}"); assert r.getheader("Location") == "/"
# tickets and cookies only work on the preview they were made for
assert req(f"{loc.path}?{loc.query}", host="app-hcb-pr-6.up.railway.app").status == 400
assert req("/", host="app-hcb-pr-6.up.railway.app", cookie=cookie).status == 302
print("ok")
# signed in: the whole app is passed through except the web console; dashboard only on the base preview
assert req("/admin", cookie=cookie).status == 503 and req("/x", method="DELETE", cookie=cookie).status == 503
assert req("/__web_console/repl_sessions/1", cookie=cookie).status == 404
r = sign_in("good", "https://auth.test/__dashboard"); loc2 = urllib.parse.urlsplit(r.getheader("Location"))
base_cookie = req(f"{loc2.path}?{loc2.query}", host="auth.test").getheader("Set-Cookie").split(";")[0]
assert req("/__dashboard", host="auth.test", cookie=base_cookie).status == 200  # no Railway token: shows how to add one
assert req("/__dashboard", cookie=cookie).status == 503  # on a PR preview it's just an app path
assert req("/__dashboard", host="auth.test").status == 302  # still behind sign-in
print("ok (app + dashboard)")
assert all(o not in "/users/auth?return_to=%2Fadmin" for o in proxy.ORIGINS)
assert "http%3A%2F%2Flocalhost%3A1" in proxy.ORIGINS and "http://localhost:1" in proxy.ORIGINS
print("ok (origins)")
