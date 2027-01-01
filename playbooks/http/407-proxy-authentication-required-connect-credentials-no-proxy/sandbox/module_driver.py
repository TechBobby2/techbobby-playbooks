"""Runs every proxyguard.py check (or the stress loop) in this process and prints JSON."""
from __future__ import annotations

import json
import random
import sys
import time
import urllib.error

import proxyguard

URLLIB_ERROR = urllib.error.URLError("Tunnel connection failed: 407 Proxy Authentication Required")


def _httpx_error(message: str):
    import httpx
    return httpx.ProxyError(message)


def _requests_error():
    import requests
    error = requests.exceptions.ProxyError("Unable to connect to proxy")
    error.__cause__ = OSError("Tunnel connection failed: 407 Proxy Authentication Required")
    return error


def _aiohttp_error():
    import types
    import aiohttp
    request_info = types.SimpleNamespace(real_url="http://proxy.example:3128")
    return aiohttp.ClientHttpProxyError(request_info, (), status=407,
                                        message="Proxy Authentication Required")


def check(name: str) -> tuple[str, bool]:
    if name == "classify_status_407":
        value = proxyguard.classify(407)
        return value, value == "proxy_407"
    if name == "classify_status_401":
        value = proxyguard.classify(401)
        return value, value == "origin_401"
    if name == "classify_status_200":
        value = proxyguard.classify(200)
        return value, value == "ok"
    if name == "classify_none":
        value = proxyguard.classify(None)
        return value, value == "ok"
    if name == "classify_httperror_407":
        value = proxyguard.classify(urllib.error.HTTPError("u", 407, "Proxy Authentication Required",
                                                           None, None))
        return value, value == "proxy_407"
    if name == "classify_urlerror_tunnel":
        value = proxyguard.classify(URLLIB_ERROR)
        return value, value == "tunnel_407"
    if name == "classify_httpx_proxy_error":
        value = proxyguard.classify(_httpx_error("407 Proxy Authentication Required"))
        return value, value == "tunnel_407"
    if name == "classify_requests_proxy_error":
        value = proxyguard.classify(_requests_error())
        return value, value == "tunnel_407"
    if name == "classify_aiohttp_proxy_error":
        value = proxyguard.classify(_aiohttp_error())
        return value, value == "tunnel_407"
    if name == "classify_proxy_unreachable":
        value = proxyguard.classify(_httpx_error("Unable to connect to proxy"))
        return value, value == "proxy_unreachable"
    if name == "classify_connect_error":
        import httpx
        value = proxyguard.classify(httpx.ConnectError("connection refused"))
        return value, value == "connect_failed"
    if name == "classify_other":
        value = proxyguard.classify(ValueError("407 something"))
        return value, value == "other"
    if name == "classify_curl_ok":
        value = proxyguard.classify_curl(0, "")
        return value, value == "ok"
    if name == "classify_curl_0_status_407":
        value = proxyguard.classify_curl(0, "", http_code=407)
        return value, value == "proxy_407"
    if name == "classify_curl_56_407":
        value = proxyguard.classify_curl(56, "curl: (56) CONNECT tunnel failed, response 407")
        return value, value == "tunnel_407"
    if name == "classify_curl_22_407":
        value = proxyguard.classify_curl(22, "curl: (22) The requested URL returned error: 407")
        return value, value == "proxy_407"
    if name == "classify_curl_22_other":
        value = proxyguard.classify_curl(22, "curl: (22) The requested URL returned error: 404")
        return value, value == "http_error"
    if name == "classify_curl_7":
        value = proxyguard.classify_curl(7, "curl: (7) Failed to connect")
        return value, value == "connect_failed"
    if name == "classify_curl_6_host":
        value = proxyguard.classify_curl(6, "curl: (6) Could not resolve host: example.invalid")
        return value, value == "host_unresolved"
    if name == "classify_curl_5_proxy":
        value = proxyguard.classify_curl(5, "curl: (5) Could not resolve proxy: proxy.invalid")
        return value, value == "proxy_unreachable"
    if name == "classify_curl_0_status_407_str":
        value = proxyguard.classify_curl(0, "", http_code="407")
        return value, value == "proxy_407"
    if name == "classify_curl_0_status_407_spaced":
        value = proxyguard.classify_curl(0, "", http_code=" 407 ")
        return value, value == "proxy_407"
    if name == "classify_curl_0_status_000_str":
        value = proxyguard.classify_curl(0, "", http_code="000")
        return value, value == "ok"
    if name == "classify_curl_0_status_unparsed":
        value = proxyguard.classify_curl(0, "", http_code="n/a")
        return value, value == "ok"
    if name == "redact_password":
        value = proxyguard.redact("http://ops:p%40ss@proxy.example:3128")
        return value, value == "http://ops:***@proxy.example:3128"
    if name == "redact_no_userinfo":
        value = proxyguard.redact("http://proxy.example:3128")
        return value, value == "http://proxy.example:3128"
    if name == "redact_user_only":
        value = proxyguard.redact("http://ops@proxy.example:3128")
        return value, value == "http://ops@proxy.example:3128"
    if name == "with_credentials_encodes":
        value = proxyguard.with_credentials("http://proxy.example:3128", "ops", "p@ss:1")
        return value, value == "http://ops:p%40ss%3A1@proxy.example:3128"
    if name == "credentials_roundtrip":
        raw = proxyguard.with_credentials("http://proxy.example:3128", "ops", "p@ss")
        value = proxyguard.redact(raw)
        return value, value == "http://ops:***@proxy.example:3128"
    if name == "bypass_star":
        value = proxyguard.bypasses("api.example.com", 443, "*")
        return str(value), value is True
    if name == "bypass_exact":
        value = proxyguard.bypasses("127.0.0.1", 8080, "127.0.0.1")
        return str(value), value is True
    if name == "bypass_suffix":
        value = proxyguard.bypasses("api.example.com", 443, "example.com")
        return str(value), value is True
    if name == "bypass_dot_suffix":
        value = proxyguard.bypasses("api.example.com", 443, ".example.com")
        return str(value), value is True
    if name == "bypass_cidr":
        value = proxyguard.bypasses("10.1.2.3", 443, "10.0.0.0/8")
        return str(value), value is True
    if name == "bypass_cidr_nomatch":
        value = proxyguard.bypasses("192.168.1.1", 443, "10.0.0.0/8")
        return str(value), value is False
    if name == "bypass_wrong_port":
        value = proxyguard.bypasses("127.0.0.1", 8080, "127.0.0.1:9")
        return str(value), value is False
    if name == "bypass_right_port":
        value = proxyguard.bypasses("127.0.0.1", 8080, "127.0.0.1:8080")
        return str(value), value is True
    if name == "bypass_localhost_ip":
        value = proxyguard.bypasses("127.0.0.1", 80, "localhost")
        return str(value), value is False
    if name == "bypass_empty":
        value = proxyguard.bypasses("example.com", 80, "")
        return str(value), value is False
    if name == "env_lower_wins":
        value = proxyguard.env_proxy("http", "example.com", 80,
                                     {"HTTP_PROXY": "http://upper:1", "http_proxy": "http://lower:2"})
        return str(value), value == ("http://lower:2", "proxy")
    if name == "env_upper_httpoxy":
        value = proxyguard.env_proxy("http", "example.com", 80,
                                     {"HTTP_PROXY": "http://upper:1", "REQUEST_METHOD": "GET"})
        return str(value), value == (None, "httpoxy")
    if name == "env_lower_request_method":
        value = proxyguard.env_proxy("http", "example.com", 80,
                                     {"http_proxy": "http://lower:2", "REQUEST_METHOD": "GET"})
        return str(value), value == ("http://lower:2", "proxy")
    if name == "env_all_proxy":
        value = proxyguard.env_proxy("http", "example.com", 80, {"ALL_PROXY": "http://all:3"})
        return str(value), value == ("http://all:3", "proxy")
    if name == "env_no_proxy_exact":
        value = proxyguard.env_proxy("http", "127.0.0.1", 8080,
                                     {"HTTP_PROXY": "http://p:1", "NO_PROXY": "127.0.0.1"})
        return str(value), value == (None, "no_proxy")
    if name == "env_no_proxy_cidr":
        value = proxyguard.env_proxy("http", "127.0.0.1", 8080,
                                     {"HTTP_PROXY": "http://p:1", "NO_PROXY": "127.0.0.0/8"})
        return str(value), value == (None, "no_proxy")
    if name == "env_no_proxy_miss":
        value = proxyguard.env_proxy("http", "127.0.0.1", 8080,
                                     {"HTTP_PROXY": "http://p:1", "NO_PROXY": "localhost"})
        return str(value), value == ("http://p:1", "proxy")
    if name == "env_https_specific":
        value = proxyguard.env_proxy("https", "example.com", 443,
                                     {"https_proxy": "http://s:4", "HTTP_PROXY": "http://h:1"})
        return str(value), value == ("http://s:4", "proxy")
    if name == "env_https_http_only":
        value = proxyguard.env_proxy("https", "example.com", 443, {"HTTP_PROXY": "http://h:1"})
        return str(value), value == (None, "none")
    if name == "env_none":
        value = proxyguard.env_proxy("http", "example.com", 80, {})
        return str(value), value == (None, "none")
    raise KeyError(name)


CHECKS = [
    "classify_status_407", "classify_status_401", "classify_status_200", "classify_none",
    "classify_httperror_407", "classify_urlerror_tunnel", "classify_httpx_proxy_error",
    "classify_requests_proxy_error", "classify_aiohttp_proxy_error", "classify_proxy_unreachable",
    "classify_connect_error", "classify_other", "classify_curl_ok", "classify_curl_0_status_407",
    "classify_curl_56_407", "classify_curl_22_407", "classify_curl_22_other",
    "classify_curl_7", "classify_curl_6_host", "classify_curl_5_proxy",
    "classify_curl_0_status_407_str", "classify_curl_0_status_407_spaced",
    "classify_curl_0_status_000_str", "classify_curl_0_status_unparsed",
    "redact_password", "redact_no_userinfo",
    "redact_user_only", "with_credentials_encodes", "credentials_roundtrip", "bypass_star",
    "bypass_exact", "bypass_suffix", "bypass_dot_suffix", "bypass_cidr", "bypass_cidr_nomatch",
    "bypass_wrong_port", "bypass_right_port", "bypass_localhost_ip", "bypass_empty",
    "env_lower_wins", "env_upper_httpoxy", "env_lower_request_method", "env_all_proxy",
    "env_no_proxy_exact", "env_no_proxy_cidr", "env_no_proxy_miss", "env_https_specific",
    "env_https_http_only", "env_none",
]

STRESS_ROUNDS = 50
STRESS_CALLS = 200


def stress() -> dict:
    rng = random.Random(106)
    hosts = ["127.0.0.1", "10.1.2.3", "api.example.com", "localhost", "sub.internal.example"]
    entries = ["", "*", "127.0.0.1", "example.com", ".example.com", "10.0.0.0/8", "localhost",
               "127.0.0.1:8080", "internal.example"]
    combos = [{"scheme": rng.choice(["http", "https"]), "host": rng.choice(hosts),
               "port": rng.choice([80, 443, 8080]),
               "no_proxy": rng.choice(entries), "proxy": rng.choice(["lower", "upper", "all"]),
               "request_method": rng.choice([None, "GET"])} for _ in range(STRESS_CALLS)]
    start = time.perf_counter()
    errors = 0
    checksum = 0
    for _ in range(STRESS_ROUNDS):
        for combo in combos:
            env = {"NO_PROXY": combo["no_proxy"]}
            if combo["proxy"] == "lower":
                env["http_proxy" if combo["scheme"] == "http" else "https_proxy"] = "http://p:1"
            elif combo["proxy"] == "upper":
                env["HTTP_PROXY" if combo["scheme"] == "http" else "HTTPS_PROXY"] = "http://p:1"
            else:
                env["ALL_PROXY"] = "http://p:1"
            if combo["request_method"]:
                env["REQUEST_METHOD"] = combo["request_method"]
            try:
                url, reason = proxyguard.env_proxy(combo["scheme"], combo["host"], combo["port"], env)
                checksum += (1 if url else 0) + len(reason)
            except Exception:                                              # noqa: BLE001
                errors += 1
    wall = (time.perf_counter() - start) * 1000.0
    return {"tasks": STRESS_CALLS, "rounds": STRESS_ROUNDS, "errors": errors,
            "checksum": checksum, "wall_ms": round(wall, 1)}


def main() -> None:
    if sys.argv[1] == "stress":
        print(json.dumps(stress()))
        return
    if sys.argv[1] == "all":
        out = {}
        for name in CHECKS:
            result, ok = check(name)
            out[name] = {"result": result, "ok": bool(ok)}
        print(json.dumps({"checks": out}))
        return
    result, ok = check(sys.argv[1])
    print(json.dumps({"result": result, "ok": bool(ok)}))


if __name__ == "__main__":
    main()
