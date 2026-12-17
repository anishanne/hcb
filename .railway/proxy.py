# Small front for a dev-mode HCB preview. It has no public domain: the only way in is the `gate` service
# (Caddy, asking the `oauth` service, oauth2-proxy, who is signed in; both configured in Railway, not in this repo),
# which forwards to this over Railway's private network. This file only does dev-server plumbing:
#   - a "starting up" page while Rails boots after a deploy or a wake from sleep
#   - blocks the dev-mode web console (it runs code on the server)
#   - makes Rails, which thinks it lives at http://localhost:5000, answer with relative links
#   - serves the preview dashboard on the base preview
import http.client, os, sys, threading, time, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import socket
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python -I, which leaves this dir off the path
import dashboard

UPSTREAM = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
ORIGINS = [o for scheme in ("http", "https") for b in [f"{scheme}://localhost:{UPSTREAM}"] for o in (b, urllib.parse.quote(b, safe=""))]
WARM = threading.Event()
BOOTED = float(os.environ.get("PREVIEW_BOOT_AT", time.time()))
BASE = os.environ.get("RAILWAY_ENVIRONMENT_NAME") == os.environ.get("PREVIEW_BASE_ENV", "preview-base")
DROP = ("host", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-forwarded-ssl", "x-forwarded-port",
        "x-real-ip", "connection", "authorization", "x-forwarded-user", "x-forwarded-email",
        "x-forwarded-preferred-username", "x-forwarded-groups", "x-forwarded-access-token",
        "x-auth-request-user", "x-auth-request-email")
STARTING = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="refresh" content="10"><title>Starting up</title>
<style>body{font:16px system-ui;display:grid;place-items:center;height:90vh;margin:0;text-align:center;color:#333}
@media(prefers-color-scheme:dark){body{background:#17171d;color:#ddd}}
.s{width:36px;height:36px;margin:0 auto 20px;border:4px solid #8884;border-top-color:#ec3750;border-radius:50%;animation:r .8s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}p{margin:6px}small{opacity:.7}</style>
<body><div><div class="s" role="status" aria-label="Loading"></div>
<p>This preview was asleep and is starting up.</p>
<p><small><span id="t">{n}</span>s so far. It usually takes about 10 seconds.</small></p></div>
<script>let t={n};setInterval(()=>{document.getElementById("t").textContent=++t},1000)
setInterval(()=>fetch("/__preview_ready",{cache:"no-store"}).then(r=>{if(r.ok)location.reload()},()=>{}),500)</script>"""

def warm_rails():
    # Warm the actual page in one request. Keep retries inside this process so
    # waiting for Puma doesn't fork curl every 100ms on an already busy VM.
    failures = 0
    while failures < 3:
        c = http.client.HTTPConnection("127.0.0.1", UPSTREAM, timeout=60)
        try:
            c.request("GET", "/users/auth", headers={"Host": f"localhost:{UPSTREAM}"})
            response = c.getresponse()
            response.read()
            print(f"[railway] warm-up HTTP {response.status} after {time.time() - BOOTED:.3f}s", flush=True)
            if response.status == 200:
                WARM.set()
                return
        except ConnectionRefusedError:
            time.sleep(0.1)
            continue
        except (OSError, http.client.HTTPException) as exc:
            print(f"[railway] warm-up failed: {exc}", flush=True)
        finally:
            c.close()
        failures += 1
        time.sleep(0.5)

def strip_gate_cookie(cookie):  # Rails never needs the gate's session cookie
    return "; ".join(p for p in cookie.split(";") if not p.strip().startswith("_oauth2_proxy"))

class H(BaseHTTPRequestHandler):
    # Let the gate reuse its connection for readiness polls, the first page
    # and assets. A new TCP connection can cost a full cross-region round trip.
    protocol_version = "HTTP/1.1"
    timeout = 30
    disable_nagle_algorithm = True

    def end_headers(self):
        if self.close_connection:
            self.send_header("Connection", "close")
        super().end_headers()

    def _go(self, body=True):
        # Some paths return without reading the request body. Only reuse the
        # socket for bodyless reads so no bytes can spill into the next request.
        if self.command not in ("GET", "HEAD") or "Content-Length" in self.headers or "Transfer-Encoding" in self.headers:
            self.close_connection = True
        path = self.path.split("?")[0]
        if "/__web_console" in path or ".." in path:
            return self._status(404)
        if path == "/__preview_ready":  # the starting page polls this and reloads the moment Rails is warm
            return self._status(204 if WARM.is_set() else 503)
        if BASE and path.startswith("/__dashboard"):
            return dashboard.handle(self, path, self.headers.get("X-Auth-Request-User") or "")  # set by the gate from oauth2-proxy
        length = int(self.headers.get("Content-Length") or 0)
        payload = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in DROP}
        headers["Host"] = f"localhost:{UPSTREAM}"
        if "Cookie" in headers: headers["Cookie"] = strip_gate_cookie(headers["Cookie"])
        if "Origin" in headers: headers["Origin"] = f"http://localhost:{UPSTREAM}"
        if "Referer" in headers: headers["Referer"] = f"http://localhost:{UPSTREAM}/"
        c = http.client.HTTPConnection("127.0.0.1", UPSTREAM, timeout=120)
        try:
            c.request(self.command, self.path, body=payload, headers=headers)
        except ConnectionRefusedError:  # Rails is still booting (fresh deploy or waking from sleep)
            return self._starting(body)
        r = c.getresponse()
        data = r.read()
        # A later successful login page also recovers from transient errors
        # that outlasted the warm-up retries.
        if path == "/users/auth" and self.command == "GET" and r.status == 200:
            WARM.set()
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
    def _redirect(self, url):
        self.send_response(303); self.send_header("Location", url); self.send_header("Content-Length", "0"); self.end_headers()
    def _html(self, code, page):
        page = page.encode(); self.send_response(code); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page))); self.end_headers()
        if self.command != "HEAD": self.wfile.write(page)
    def _starting(self, body=True):
        n = int(time.time() - BOOTED)
        page = STARTING.replace("{n}", str(n)).encode()
        self.send_response(503); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Retry-After", "5"); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(page))); self.end_headers()
        if body: self.wfile.write(page)
    def _status(self, code):
        self.send_response(code)
        if code != 204: self.send_header("Content-Length", "0")
        self.end_headers()
    def do_GET(self): self._go()
    def do_HEAD(self): self._go(False)
    def do_POST(self): self._go()
    def do_PUT(self): self._go()
    def do_PATCH(self): self._go()
    def do_DELETE(self): self._go()
    def log_message(self, *a): pass

class DualStack(ThreadingHTTPServer):
    address_family = socket.AF_INET6  # Railway's private network can be IPv6; "::" also takes IPv4 on Linux

if __name__ == "__main__":
    server = DualStack(("::", int(sys.argv[1])), H)
    threading.Thread(target=warm_rails, daemon=True).start()
    server.serve_forever()
