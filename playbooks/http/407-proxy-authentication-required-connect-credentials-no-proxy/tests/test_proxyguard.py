from __future__ import annotations

import types
import urllib.error

import pytest

import proxyguard


def httpx_error(message):
    import httpx
    return httpx.ProxyError(message)


def test_classify_ok_values():
    assert proxyguard.classify(None) == "ok"
    assert proxyguard.classify(200) == "ok"
    assert proxyguard.classify(301) == "ok"


def test_classify_proxy_407_status():
    assert proxyguard.classify(407) == "proxy_407"


def test_classify_origin_401_status():
    assert proxyguard.classify(401) == "origin_401"


def test_classify_http_error_407():
    error = urllib.error.HTTPError("http://x", 407, "Proxy Authentication Required", None, None)
    assert proxyguard.classify(error) == "proxy_407"


def test_classify_http_error_401():
    error = urllib.error.HTTPError("http://x", 401, "Unauthorized", None, None)
    assert proxyguard.classify(error) == "origin_401"


def test_classify_quoted_message_argument():
    error = urllib.error.HTTPError("http://x", 404, "Not Found", None, None)
    assert proxyguard.classify(error) == "http_error"


def test_classify_urlerror_tunnel_407():
    error = urllib.error.URLError("Tunnel connection failed: 407 Proxy Authentication Required")
    assert proxyguard.classify(error) == "tunnel_407"


def test_classify_urlerror_tunnel_502():
    error = urllib.error.URLError("Tunnel connection failed: 502 Bad Gateway")
    assert proxyguard.classify(error) == "tunnel_failed"


def test_classify_httpx_proxy_error_message():
    assert proxyguard.classify(httpx_error("407 Proxy Authentication Required")) == "tunnel_407"


def test_classify_httpx_proxy_unreachable():
    assert proxyguard.classify(httpx_error("Unable to connect to proxy")) == "proxy_unreachable"


def test_classify_requests_proxy_error_cause_chain():
    import requests
    error = requests.exceptions.ProxyError("Unable to connect to proxy")
    error.__cause__ = OSError("Tunnel connection failed: 407 Proxy Authentication Required")
    assert proxyguard.classify(error) == "tunnel_407"


def test_classify_aiohttp_proxy_error():
    import aiohttp
    info = types.SimpleNamespace(real_url="http://proxy:3128")
    error = aiohttp.ClientHttpProxyError(info, (), status=407, message="Proxy Authentication Required")
    assert proxyguard.classify(error) == "tunnel_407"


def test_classify_connect_error():
    import httpx
    assert proxyguard.classify(httpx.ConnectError("refused")) == "connect_failed"


def test_classify_unknown_exception():
    assert proxyguard.classify(ValueError("407 is a number")) == "other"


def test_classify_curl_codes():
    assert proxyguard.classify_curl(0, "") == "ok"
    assert proxyguard.classify_curl(56, "curl: (56) CONNECT tunnel failed, response 407") == "tunnel_407"
    assert proxyguard.classify_curl(56, "curl: (56) CONNECT tunnel failed, response 403") == "tunnel_failed"
    assert proxyguard.classify_curl(7, "curl: (7) Failed to connect") == "connect_failed"


def test_classify_curl_plain_407_exit_zero_needs_the_status():
    # curl -sS without --fail exits 0 and prints the proxy's 407 body: only -w %{http_code}
    # tells it apart from a 200.
    assert proxyguard.classify_curl(0, "", http_code=407) == "proxy_407"
    assert proxyguard.classify_curl(0, "", http_code=200) == "ok"


def test_classify_curl_fail_22_407_is_the_proxy_challenge():
    stderr = "curl: (22) The requested URL returned error: 407"
    assert proxyguard.classify_curl(22, stderr) == "proxy_407"
    assert proxyguard.classify_curl(22, "curl: (22) The requested URL returned error: 404") == \
        "http_error"
    assert proxyguard.classify_curl(22, "", http_code=407) == "proxy_407"


def test_classify_curl_exit_6_is_the_host_not_the_proxy():
    assert proxyguard.classify_curl(
        6, "curl: (6) Could not resolve host: example.invalid") == "host_unresolved"
    assert proxyguard.classify_curl(
        5, "curl: (5) Could not resolve proxy: proxy.invalid") == "proxy_unreachable"


def test_classify_curl_tunnel_407_is_not_taken_for_plain_407():
    assert proxyguard.classify_curl(
        56, "curl: (56) CONNECT tunnel failed, response 407") == "tunnel_407"


def test_classify_curl_accepts_the_status_as_text():
    # curl's -w %{http_code} output usually reaches Python as a string.
    assert proxyguard.classify_curl(0, "", http_code="407") == "proxy_407"
    assert proxyguard.classify_curl(0, "", http_code=" 407 ") == "proxy_407"
    assert proxyguard.classify_curl(22, "", http_code="407") == "proxy_407"


def test_classify_curl_ignores_a_status_that_is_not_407_or_not_a_number():
    assert proxyguard.classify_curl(0, "", http_code="000") == "ok"
    assert proxyguard.classify_curl(0, "", http_code="200") == "ok"
    assert proxyguard.classify_curl(0, "", http_code="n/a") == "ok"
    assert proxyguard.classify_curl(
        22, "curl: (22) The requested URL returned error: 404", http_code="404") == "http_error"


@pytest.mark.parametrize("url,expected", [
    ("http://ops:p%40ss@proxy.example:3128", "http://ops:***@proxy.example:3128"),
    ("http://proxy.example:3128", "http://proxy.example:3128"),
    ("http://ops@proxy.example:3128", "http://ops@proxy.example:3128"),
    ("https://a:b@proxy.example/", "https://a:***@proxy.example/"),
])
def test_redact(url, expected):
    assert proxyguard.redact(url) == expected


def test_with_credentials_encodes_reserved_characters():
    built = proxyguard.with_credentials("http://proxy.example:3128", "ops", "p@ss:1")
    assert built == "http://ops:p%40ss%3A1@proxy.example:3128"


def test_with_credentials_replaces_existing_userinfo():
    built = proxyguard.with_credentials("http://old:old@proxy.example:3128", "ops", "new")
    assert built == "http://ops:new@proxy.example:3128"


def test_credentials_roundtrip_redacts_the_password():
    built = proxyguard.with_credentials("http://proxy.example:3128", "ops", "p@ss")
    assert proxyguard.redact(built) == "http://ops:***@proxy.example:3128"


@pytest.mark.parametrize("host,port,no_proxy,expected", [
    ("api.example.com", 443, "*", True),
    ("127.0.0.1", 8080, "127.0.0.1", True),
    ("api.example.com", 443, "example.com", True),
    ("api.example.com", 443, ".example.com", True),
    ("notexample.com", 443, "example.com", False),
    ("10.1.2.3", 443, "10.0.0.0/8", True),
    ("192.168.1.1", 443, "10.0.0.0/8", False),
    ("127.0.0.1", 8080, "127.0.0.1:9", False),
    ("127.0.0.1", 8080, "127.0.0.1:8080", True),
    ("127.0.0.1", 80, "localhost", False),
    ("example.com", 80, "", False),
    ("example.com", 80, None, False),
    ("example.com", 443, "http://example.com", True),
    ("api.internal", 80, "internal, example.com", True),
])
def test_bypasses(host, port, no_proxy, expected):
    assert proxyguard.bypasses(host, port, no_proxy) is expected


def test_env_proxy_lowercase_wins():
    env = {"HTTP_PROXY": "http://upper:1", "http_proxy": "http://lower:2"}
    assert proxyguard.env_proxy("http", "example.com", 80, env) == ("http://lower:2", "proxy")


def test_env_proxy_httpoxy_ignores_uppercase():
    env = {"HTTP_PROXY": "http://upper:1", "REQUEST_METHOD": "GET"}
    assert proxyguard.env_proxy("http", "example.com", 80, env) == (None, "httpoxy")


def test_env_proxy_lowercase_survives_request_method():
    env = {"http_proxy": "http://lower:2", "REQUEST_METHOD": "GET"}
    assert proxyguard.env_proxy("http", "example.com", 80, env) == ("http://lower:2", "proxy")


def test_env_proxy_all_proxy_fallback():
    assert proxyguard.env_proxy("http", "example.com", 80, {"ALL_PROXY": "http://all:3"}) == (
        "http://all:3", "proxy")


def test_env_proxy_no_proxy_forms():
    env = {"HTTP_PROXY": "http://p:1", "NO_PROXY": "127.0.0.1"}
    assert proxyguard.env_proxy("http", "127.0.0.1", 8080, env) == (None, "no_proxy")
    env = {"HTTP_PROXY": "http://p:1", "NO_PROXY": "127.0.0.0/8"}
    assert proxyguard.env_proxy("http", "127.0.0.1", 8080, env) == (None, "no_proxy")
    env = {"HTTP_PROXY": "http://p:1", "NO_PROXY": "localhost"}
    assert proxyguard.env_proxy("http", "127.0.0.1", 8080, env) == ("http://p:1", "proxy")


def test_env_proxy_https_not_taken_from_http_proxy():
    assert proxyguard.env_proxy("https", "example.com", 443, {"HTTP_PROXY": "http://h:1"}) == (
        None, "none")


def test_env_proxy_https_specific():
    env = {"https_proxy": "http://s:4", "HTTP_PROXY": "http://h:1"}
    assert proxyguard.env_proxy("https", "example.com", 443, env) == ("http://s:4", "proxy")


def test_env_proxy_empty():
    assert proxyguard.env_proxy("http", "example.com", 80, {}) == (None, "none")
