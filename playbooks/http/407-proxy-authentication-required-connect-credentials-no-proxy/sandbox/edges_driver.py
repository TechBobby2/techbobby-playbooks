"""Edge cases for the 407 runbook. One case per process; prints {"result": "..."}.

    python3 edges_driver.py <case>
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import warnings

warnings.simplefilter("ignore")

HERE = __import__("pathlib").Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lab  # noqa: E402


def norm(text: str) -> str:
    text = re.sub(r"port=\d+", "port=<port>", text)
    text = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:<port>", text)
    return " ".join(text.split())


def case_hierarchy_requests() -> str:
    import requests
    proxy_error = requests.exceptions.ProxyError("x")
    return (f"ConnectionError={isinstance(proxy_error, requests.exceptions.ConnectionError)} "
            f"RequestException={isinstance(proxy_error, requests.exceptions.RequestException)} "
            f"OSError={isinstance(proxy_error, OSError)}")


def case_hierarchy_httpx() -> str:
    import httpx
    proxy_error = httpx.ProxyError("x")
    return (f"TransportError={isinstance(proxy_error, httpx.TransportError)} "
            f"HTTPError={isinstance(proxy_error, httpx.HTTPError)} "
            f"OSError={isinstance(proxy_error, OSError)}")


def case_hierarchy_aiohttp() -> str:
    import aiohttp
    proxy_error = aiohttp.ClientHttpProxyError(None, (), status=407, message="x")
    return (f"ClientResponseError={isinstance(proxy_error, aiohttp.ClientResponseError)} "
            f"ClientConnectionError={isinstance(proxy_error, aiohttp.ClientConnectionError)} "
            f"ClientError={isinstance(proxy_error, aiohttp.ClientError)}")


def case_hierarchy_urllib() -> str:
    proxy_error = urllib.error.URLError("x")
    return (f"OSError={isinstance(proxy_error, OSError)} "
            f"HTTPError={isinstance(proxy_error, urllib.error.HTTPError)}")


def _lab_up(auth: str | None = "user:p@ss"):
    http = lab.Origin()
    https = lab.Origin(tls=True)
    proxy = lab.Proxy(auth)
    return http, https, proxy


def case_requests_cause_chain() -> str:
    import requests
    http, https, proxy = _lab_up()
    try:
        requests.get(https.url("/x"), proxies={"https": proxy.url()}, timeout=5, verify=False)
        return "no exception"
    except Exception as exc:                                               # noqa: BLE001
        parts = [type(exc).__name__]
        seen = 0
        current = exc
        while current is not None and seen < 5:
            current = current.__cause__ or current.__context__
            if current is None:
                break
            parts.append(f"{type(current).__name__}: {norm(str(current))[:90]}")
            seen += 1
        return " -> ".join(parts)


def case_curl_fail_http407() -> str:
    http, _https, proxy = _lab_up()
    done = subprocess.run(["curl", "-sS", "--fail", "-x", proxy.url(), http.url("/x")],
                          capture_output=True, text=True, timeout=20)
    last = done.stderr.strip().splitlines()[-1] if done.stderr.strip() else ""
    return f"exit {done.returncode} {last}"


def case_curl_wrong_user_https() -> str:
    _http, https, proxy = _lab_up()
    done = subprocess.run(["curl", "-sS", "-k", "-x", proxy.url("user:wrong"), https.url("/x")],
                          capture_output=True, text=True, timeout=20)
    last = done.stderr.strip().splitlines()[-1] if done.stderr.strip() else ""
    return f"exit {done.returncode} {last}"


def _bare_proxy_407() -> lab.Proxy:
    """A proxy that answers 407 with no Proxy-Authenticate header."""
    import socketserver

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = self.request.recv(4096)
                if not chunk:
                    break
                data += chunk
            self.request.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                                 b"Content-Length: 0\r\nConnection: close\r\n\r\n")

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = True

    server = Server(("127.0.0.1", 0), Handler)
    import threading
    threading.Thread(target=server.serve_forever, daemon=True).start()
    holder = type("Bare", (), {})()
    holder.port = server.server_address[1]
    holder.url = lambda: f"http://127.0.0.1:{holder.port}"
    holder.close = lambda: (server.shutdown(), server.server_close())
    return holder


def case_407_without_challenge() -> str:
    import requests
    proxy = _bare_proxy_407()
    response = requests.get("http://example.invalid/x", proxies={"http": proxy.url()}, timeout=5)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy.url()}))
    try:
        opener.open("http://example.invalid/x", timeout=5)
        urllib_part = "no-exception"
    except urllib.error.HTTPError as exc:
        urllib_part = f"HTTPError {exc.code}"
    proxy.close()
    return f"requests={response.status_code} urllib={urllib_part}"


def case_origin_401_through_proxy() -> str:
    import http.server
    import threading
    import socketserver
    import requests

    class Origin401(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            body = b"who are you\n"
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="origin"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Origin401)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proxy = lab.Proxy("user:p@ss")
    url = f"http://127.0.0.1:{server.server_address[1]}/x"
    response = requests.get(url, proxies={"http": proxy.url("user:p%40ss")}, timeout=5)
    proxy.close()
    server.shutdown()
    server.server_close()
    return f"status={response.status_code} body={response.text.strip()}"


def case_proxy_url_without_scheme() -> str:
    import requests
    try:
        requests.get("http://example.invalid/x", proxies={"http": "127.0.0.1:3128"}, timeout=3)
        return "no exception"
    except Exception as exc:                                               # noqa: BLE001
        return f"{type(exc).__name__}: {norm(str(exc))[:80]}"


def case_socks_without_pysocks() -> str:
    import requests
    try:
        requests.get("http://example.invalid/x", proxies={"http": "socks5://127.0.0.1:1080"},
                     timeout=3)
        return "no exception"
    except Exception as exc:                                               # noqa: BLE001
        return f"{type(exc).__name__}: {norm(str(exc))[:80]}"


def case_getproxies_scan() -> str:
    saved = dict(os.environ)
    try:
        for key in list(os.environ):
            if key.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy",
                               "request_method", "ftp_proxy"):
                os.environ.pop(key)
        os.environ["HTTP_PROXY"] = "http://upper:1"
        os.environ["http_proxy"] = "http://lower:2"
        first = urllib.request.getproxies().get("http")
        os.environ["REQUEST_METHOD"] = "GET"
        del os.environ["http_proxy"]
        second = urllib.request.getproxies().get("http")
        return f"both={first} upper_only_plus_request_method={second}"
    finally:
        os.environ.clear()
        os.environ.update(saved)


def case_manual_proxy_authorization() -> str:
    import requests
    http = lab.Origin()
    proxy = lab.Proxy("user:p@ss")
    token = "Basic dXNlcjpwQHNz"
    response = requests.get(http.url("/x"), proxies={"http": proxy.url()},
                            headers={"Proxy-Authorization": token}, timeout=5)
    leaked = any("proxy-authorization" in hit["headers"] for hit in http.hits)
    proxy.close()
    http.close()
    return f"status={response.status_code} origin_saw_proxy_authorization={leaked}"


def case_urllib_handler_preemptive() -> str:
    http = lab.Origin()
    proxy = lab.Proxy("user:p@ss")
    manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    manager.add_password(None, proxy.url(), "user", "p@ss")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy.url()}),
                                         urllib.request.ProxyBasicAuthHandler(manager))
    with opener.open(http.url("/x"), timeout=5) as response:
        status = response.status
    descriptions = [entry["proxy_authorization"] for entry in proxy.log]
    proxy.close()
    http.close()
    return f"status={status} proxy_authorization_per_request={descriptions}"


def case_httpx_trust_env_off() -> str:
    import httpx
    origin = lab.Origin()
    saved = dict(os.environ)
    try:
        os.environ["HTTP_PROXY"] = "http://127.0.0.1:9"
        rows = []
        for trust in (False, True):
            try:
                with httpx.Client(trust_env=trust, timeout=2) as client:
                    response = client.get(origin.url("/x"))
                rows.append(f"trust_env={trust}:status={response.status_code}")
            except Exception as exc:                                       # noqa: BLE001
                rows.append(f"trust_env={trust}:{type(exc).__name__}")
        return " ".join(rows)
    finally:
        os.environ.clear()
        os.environ.update(saved)
        origin.close()


CASES = {
    "hierarchy_requests": case_hierarchy_requests,
    "hierarchy_httpx": case_hierarchy_httpx,
    "hierarchy_aiohttp": case_hierarchy_aiohttp,
    "hierarchy_urllib": case_hierarchy_urllib,
    "requests_cause_chain": case_requests_cause_chain,
    "curl_fail_http407": case_curl_fail_http407,
    "curl_wrong_user_https": case_curl_wrong_user_https,
    "407_without_challenge": case_407_without_challenge,
    "origin_401_through_proxy": case_origin_401_through_proxy,
    "proxy_url_without_scheme": case_proxy_url_without_scheme,
    "socks_without_pysocks": case_socks_without_pysocks,
    "getproxies_scan": case_getproxies_scan,
    "manual_proxy_authorization": case_manual_proxy_authorization,
    "urllib_handler_preemptive": case_urllib_handler_preemptive,
    "httpx_trust_env_off": case_httpx_trust_env_off,
}


def main() -> None:
    name = sys.argv[1]
    print(json.dumps({"result": CASES[name]()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
