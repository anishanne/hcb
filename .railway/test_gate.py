"""Exercise the actual Caddyfile with a local auth stub, echo app and real dashboard."""
import http.client
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dashboard

HOST = "gate.test"
SESSION = "_oauth2_proxy=test-session"


class Upstream(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.partition("?")[0] == "/oauth2/auth":
            allowed = SESSION in self.headers.get("Cookie", "")
            self.send_response(202 if allowed else 401)
            if allowed:
                self.send_header("X-Auth-Request-User", "fixture-member")
            self.end_headers()
        elif self.path == "/users/auth":
            self.send_response(403 if self.headers.get("Cookie") else self.server.login_status)
            self.send_header("Set-Cookie", "_bank_session=fresh")
            self.end_headers()
            self.wfile.write(b"login")
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(dict(self.headers)).encode())

    def log_message(self, *args):
        pass


def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def request(path, method="GET", body=None, **headers):
    conn = http.client.HTTPConnection("127.0.0.1", 4005, timeout=10)
    try:
        conn.request(method, path, body=body, headers={"Host": HOST, **headers})
        response = conn.getresponse()
        return response.status, response.headers, response.read()
    finally:
        conn.close()


@contextmanager
def gate(environment):
    env = dict(os.environ, PORT="4005", RAILWAY_PUBLIC_DOMAIN=HOST, RAILWAY_ENVIRONMENT_NAME=environment,
               APP_UPSTREAM="127.0.0.1:4001", OAUTH_UPSTREAM="127.0.0.1:4006", DASHBOARD_UPSTREAM="127.0.0.1:4041")
    with subprocess.Popen(["caddy", "run", "--config", "Caddyfile"], env=env) as process:
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Caddy exited during startup")
                try:
                    request("/users/auth")
                    break
                except ConnectionRefusedError:
                    time.sleep(0.05)
            else:
                raise TimeoutError("Caddy did not start")
            yield
        finally:
            process.terminate()


serve(ThreadingHTTPServer(("0.0.0.0", 4006), Upstream))
serve(dashboard.DashboardServer(("::", 4041), dashboard.Dashboard))
with gate("hcb-pr-1"):
    assert request("/", Host="other.test")[0] == 421
    status, headers, _ = request("/a?one=1&two=2", **{"X-Auth-Request-User": "visitor"})
    assert status == 302 and headers["Location"] == "/oauth2/start?rd=%2Fa%3Fone%3D1%26two%3D2", (status, headers["Location"])
    assert request("/__dashboard", Cookie=SESSION)[0] == 404
    assert request("/__web_console/repl_sessions", Cookie=SESSION)[0] == 404
    status, headers, body = request("/", Cookie=SESSION)
    assert status == 503 and headers["Cache-Control"] == "no-store" and b"/__preview_ready" in body
    assert request("/", "POST", Cookie=SESSION)[0] == 502
    app = serve(ThreadingHTTPServer(("0.0.0.0", 4001), Upstream))
    app.login_status = 500
    assert request("/__preview_ready", Cookie=SESSION)[0] == 503
    assert request("/users/auth", Cookie=SESSION)[0] == 500
    app.login_status = 200
    status, headers, body = request("/__preview_ready?ignored=1", Cookie=f"a=1; {SESSION}")
    assert status == 204 and not body and "Set-Cookie" not in headers and headers["Cache-Control"] == "no-store"
    status, _, body = request("/", Cookie=f"a=1; {SESSION}; _oauth2_proxy_1=chunk; b=2",
                              Authorization="Basic example", **{"X-Forwarded-User": "visitor"})
    forwarded = json.loads(body)
    assert status == 200 and forwarded["Cookie"] == "a=1; b=2"
    assert forwarded["Host"] == HOST and forwarded["X-Forwarded-Proto"] == "https"
    assert not {"Authorization", "X-Auth-Request-User", "X-Forwarded-User"}.intersection(forwarded)

with gate("preview-base"), patch.dict(os.environ, PREVIEW_GATE_HOST=HOST):
    assert request("/__dashboard")[0] == 302
    status, _, body = request("/__dashboard", Cookie=SESSION, **{"X-Auth-Request-User": "visitor"})
    assert status == 200 and b"fixture-member" in body and b"visitor" not in body
    assert request("/__dashboard", "HEAD", Cookie=SESSION)[2] == b""
    assert request("/__dashboard/body", Cookie=SESSION)[0] == 200
    with patch.object(dashboard, "TOKEN", "dummy"), patch.object(dashboard, "sleep_env") as sleep:
        post = {"Cookie": SESSION, "Content-Type": "application/x-www-form-urlencoded"}
        assert request("/__dashboard/sleep", "POST", "env=test", Origin="https://other.test", **post)[0] == 403
        assert request("/__dashboard/sleep", "POST", Origin="https://" + HOST, **post)[0] == 400
        sleep.assert_not_called()
        assert request("/__dashboard/sleep", "POST", "env=test", Origin="https://" + HOST, **post)[0] == 303
        sleep.assert_called_once_with("test")
print("gate and dashboard ok")
