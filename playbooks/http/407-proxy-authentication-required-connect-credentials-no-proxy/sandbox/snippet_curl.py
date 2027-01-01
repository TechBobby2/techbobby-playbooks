"""The same 407 proxy, asked with curl over plain HTTP and no credentials."""
import base64
import http.server
import subprocess
import threading

TOKEN = "Basic " + base64.b64encode(b"user:pass").decode()


class Proxy(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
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
done = subprocess.run(["curl", "-sS", "-x", PROXY, "http://example.invalid/status"],
                      capture_output=True, text=True, timeout=10)
print("rc", done.returncode, "body", done.stdout.strip())
