# Self-check for the preview front: python3 -I .railway/test_proxy.py
# Sign-in is the gate's job (oauth2-proxy); this only checks the dev-server plumbing.
import http.client, json, os, socket, sys, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

class FakeRails(BaseHTTPRequestHandler):  # echoes what it was sent, and answers with localhost links like dev Rails
    def do_GET(self):
        body = json.dumps({"headers": dict(self.headers), "link": "http://localhost:%d/x" % rails}).encode()
        self.send_response(302 if self.path == "/redirect" else 200)
        self.send_header("Location", f"http://localhost:{rails}/users/auth?return_to=http%3A%2F%2Flocalhost%3A{rails}%2Fadmin")
        self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass

def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s.server_port

rails = serve(FakeRails)
os.environ["RAILWAY_ENVIRONMENT_NAME"] = "preview-base"
sys.argv = ["proxy", "0", str(rails)]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proxy
port = serve(proxy.H)

def req(path, method="GET", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.request(method, path, headers={"Host": "gate.example", **(headers or {})})
    r = c.getresponse(); return r, r.read()

r, body = req("/", headers={"Cookie": "_oauth2_proxy=secret; _hcb_session=abc", "X-Auth-Request-User": "anishanne", "Authorization": "Basic x"})
sent = json.loads(body)["headers"]
assert r.status == 200 and sent["Host"] == f"localhost:{rails}"
assert sent["Cookie"] == "_hcb_session=abc", sent["Cookie"]  # the gate's session cookie never reaches Rails
assert "X-Auth-Request-User" not in sent and "Authorization" not in sent
assert json.loads(body)["link"] == "/x"  # Rails' localhost links made relative
r, _ = req("/redirect"); assert r.getheader("Location") == "/users/auth?return_to=%2Fadmin", r.getheader("Location")
assert req("/__web_console/repl_sessions/1")[0].status == 404 and req("/a/../b")[0].status == 404
assert req("/__dashboard", headers={"X-Auth-Request-User": "anishanne"})[0].status == 200  # base preview: dashboard (token note)
proxy.BASE = False
assert json.loads(req("/__dashboard")[1])["headers"]["Host"]  # PR preview: just an app path
proxy.UPSTREAM = 1  # nothing listening: Rails still booting
r, body = req("/"); assert r.status == 503 and b"starting up" in body
proxy.WARM_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "__pycache__", "warm-test")
if os.path.exists(proxy.WARM_FILE): os.remove(proxy.WARM_FILE)
assert req("/__preview_ready")[0].status == 503
os.makedirs(os.path.dirname(proxy.WARM_FILE), exist_ok=True); open(proxy.WARM_FILE, "w").close()
assert req("/__preview_ready")[0].status == 204; os.remove(proxy.WARM_FILE)
assert proxy.DualStack.address_family == socket.AF_INET6
print("ok")
