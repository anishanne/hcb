# Public front for a dev-mode HCB showing the logged-out home page experiment.
# GET/HEAD: the home page and static assets. GET/POST: the sign-in flow (codes go to the
# dev mailbox, which is never exposed, so nobody can finish signing in). Other GETs redirect
# to the real HCB; everything else (web-console, letter_opener, admin engines) is a 404.
import http.client, sys
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

UPSTREAM = int(sys.argv[2])
STATIC = ("/assets/", "/brand/", "/fonts/", "/hcb-home/", "/icons/", "/favicon", "/apple-touch-icon",
          "/android-chrome", "/logo", "/site.webmanifest", "/robots.txt", "/safari-pinned-tab.svg")
LOGIN = ("/users/auth", "/users/webauthn/auth_options", "/logins")
PAGES = ("/home", "/for/funders", "/for/ai-safety")  # in-app audience pages; their inquiry forms only reach the dev mailbox
LOCAL = f"localhost:{UPSTREAM}".encode()

class H(BaseHTTPRequestHandler):
    def _go(self, body=True):
        path = self.path.split("?")[0]
        login = path == LOGIN[0] or path.startswith(LOGIN) or path.startswith(PAGES)
        if "/__web_console" in path or ".." in path:
            return self._status(404)
        if self.command in ("GET", "HEAD"):
            if not (path == "/" or login or path.startswith(STATIC)):
                self.send_response(302); self.send_header("Location", "https://hcb.hackclub.com" + self.path)
                self.send_header("Content-Length", "0"); self.end_headers(); return
        elif not login:
            return self._status(404)
        length = int(self.headers.get("Content-Length") or 0)
        payload = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ("host", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
                                     "x-forwarded-ssl", "x-forwarded-port", "x-real-ip", "connection")}
        headers["Host"] = f"localhost:{UPSTREAM}"
        if "Origin" in headers: headers["Origin"] = f"http://localhost:{UPSTREAM}"
        if "Referer" in headers: headers["Referer"] = f"http://localhost:{UPSTREAM}/"
        c = http.client.HTTPConnection("127.0.0.1", UPSTREAM, timeout=120)
        c.request(self.command, self.path, body=payload, headers=headers)
        r = c.getresponse()
        data = r.read()
        if "text/html" in (r.getheader("Content-Type") or ""):  # make Rails' absolute localhost URLs relative
            for scheme in (b"https://", b"http://"):
                data = data.replace(scheme + LOCAL, b"")
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() in ("transfer-encoding", "connection", "content-length"): continue
            if k.lower() == "location":
                v = v.replace(f"https://localhost:{UPSTREAM}", "").replace(f"http://localhost:{UPSTREAM}", "")
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if body: self.wfile.write(data)
    def _status(self, code):
        self.send_response(code); self.send_header("Content-Length", "0"); self.end_headers()
    def do_GET(self): self._go()
    def do_HEAD(self): self._go(False)
    def do_POST(self): self._go()
    def do_PUT(self): self._status(404)
    def do_PATCH(self): self._status(404)
    def do_DELETE(self): self._status(404)
    def log_message(self, *a): pass

ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), H).serve_forever()
