"""Same proxy and request, credentials left out of the URL and sent after the challenge."""
import base64
import http.server
import threading
import urllib.error
import urllib.request

TOKEN = "Basic " + base64.b64encode(b"user:pass").decode()
REQUESTS = []


class Proxy(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        REQUESTS.append(bool(self.headers.get("Proxy-Authorization")))
        ok = self.headers.get("Proxy-Authorization") == TOKEN
        body = b"origin-ok\n" if ok else b"proxy says no\n"
        self.send_response(200 if ok else 407)
        if not ok:
            self.send_header("Proxy-Authenticate", 'Basic realm="lab"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


server = http.server.HTTPServer(("127.0.0.1", 0), Proxy)
threading.Thread(target=server.serve_forever, daemon=True).start()
PROXY = f"http://127.0.0.1:{server.server_address[1]}"
manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
manager.add_password(None, PROXY, "user", "pass")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY}),
                                     urllib.request.ProxyBasicAuthHandler(manager))
with opener.open("http://example.invalid/status", timeout=5) as response:
    print(response.status, response.read().decode().strip(), "requests", len(REQUESTS))
