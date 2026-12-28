from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import requests

def handler_class(port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            proto = self.headers.get("X-Forwarded-Proto", "http")
            if proto != "https":
                self.send_response(302)
                # no TLS locally, so Location is http:// here; in production it is https://
                self.send_header("Location", f"http://{self.headers['Host']}{self.path}")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"200 ok\n")
        def log_message(self, *args):
            pass
    return Handler

server = HTTPServer(("127.0.0.1", 0), handler_class(0))
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
session = requests.Session()
session.max_redirects = 5
try:
    response = session.get(f"http://127.0.0.1:{port}/", timeout=5,
                           headers={"X-Forwarded-Proto": "https"})
    print(response.status_code, response.text.strip())
finally:
    server.shutdown()
