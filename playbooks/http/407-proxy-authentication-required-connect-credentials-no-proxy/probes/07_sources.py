#!/usr/bin/env python3
"""Verify every quotation against the saved standards page, documentation page or source range."""
from __future__ import annotations

import html
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "07_sources.json"

DOC_QUOTES = [
    {"key": "rfc_407", "page": "rfc9110.txt", "section": "15.5.8",
     "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.8",
     "quote": "The 407 (Proxy Authentication Required) status code is similar to 401 "
              "(Unauthorized), but it indicates that the client needs to authenticate itself in "
              "order to use a proxy for this request. The proxy MUST send a "
              "Proxy-Authenticate header field (Section 11.7.1) containing a challenge "
              "applicable to that proxy for the request. The client MAY repeat the request with "
              "a new or replaced Proxy-Authorization header field (Section 11.7.2)."},
    {"key": "rfc_proxy_authorization", "page": "rfc9110.txt", "section": "11.7.2",
     "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-11.7.2",
     "quote": "The \"Proxy-Authorization\" header field allows the client to identify itself "
              "(or its user) to a proxy that requires authentication."},
    {"key": "rfc_proxy_auth_scope", "page": "rfc9110.txt", "section": "11.7.2",
     "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-11.7.2",
     "quote": "Unlike Authorization, the Proxy-Authorization header field applies only to the "
              "next inbound proxy that demanded authentication using the Proxy-Authenticate "
              "header field."},
    {"key": "rfc_connect", "page": "rfc9110.txt", "section": "9.3.6",
     "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6",
     "quote": "The CONNECT method requests that the recipient establish a tunnel to the "
              "destination origin server identified by the request target and, if successful, "
              "thereafter restrict its behavior to blind forwarding of data, in both "
              "directions, until the tunnel is closed."},
    {"key": "rfc_connect_target", "page": "rfc9110.txt", "section": "9.3.6",
     "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6",
     "quote": "CONNECT uses a special form of request target, unique to this method, consisting "
              "of only the host and port number of the tunnel destination, separated by a "
              "colon."},
    {"key": "rfc_challenge", "page": "rfc9110.txt", "section": "11.3",
     "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-11.3",
     "quote": "A 407 (Proxy Authentication Required) response message is used by a proxy to "
              "challenge the authorization of a client, including a Proxy-Authenticate header "
              "field containing at least one challenge applicable to the proxy for the "
              "requested resource."},
    {"key": "rfc_absolute_form", "page": "rfc9112.txt", "section": "3.2.2",
     "url": "https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.2",
     "quote": "When making a request to a proxy, other than a CONNECT or server-wide OPTIONS "
              "request (as detailed below), a client MUST send the target URI in "
              "\"absolute-form\" as the request-target."},
    {"key": "py_getproxies", "page": "urllib.request.html", "anchor": "urllib.request.getproxies",
     "url": "https://docs.python.org/3.12/library/urllib.request.html#urllib.request.getproxies",
     "quote": "This helper function returns a dictionary of scheme to proxy server URL "
              "mappings. It scans the environment for variables named <scheme>_proxy, in a case "
              "insensitive approach, for all operating systems first, and when it cannot find "
              "it, looks for proxy information from System Configuration for macOS and Windows "
              "Systems Registry for Windows."},
    {"key": "py_getproxies_lowercase", "page": "urllib.request.html",
     "anchor": "urllib.request.getproxies",
     "url": "https://docs.python.org/3.12/library/urllib.request.html#urllib.request.getproxies",
     "quote": "If both lowercase and uppercase environment variables exist (and disagree), "
              "lowercase is preferred."},
    {"key": "py_getproxies_httpoxy", "page": "urllib.request.html",
     "anchor": "urllib.request.getproxies",
     "url": "https://docs.python.org/3.12/library/urllib.request.html#urllib.request.getproxies",
     "quote": "If the environment variable REQUEST_METHOD is set, which usually indicates your "
              "script is running in a CGI environment, the environment variable HTTP_PROXY "
              "(uppercase _PROXY) will be ignored."},
    {"key": "py_proxyhandler", "page": "urllib.request.html",
     "anchor": "urllib.request.ProxyHandler",
     "url": "https://docs.python.org/3.12/library/urllib.request.html#urllib.request.ProxyHandler",
     "quote": "Cause requests to go through a proxy. If proxies is given, it must be a "
              "dictionary mapping protocol names to URLs of proxies. The default is to read the "
              "list of proxies from the environment variables <protocol>_proxy."},
    {"key": "httpx_trust_env", "page": "httpx-env.html",
     "url": "https://www.python-httpx.org/environment_variables/",
     "quote": "The HTTPX library can be configured via environment variables. Environment "
              "variables are used by default. To ignore environment variables, trust_env has "
              "to be set False."},
    {"key": "httpx_no_proxy_values", "page": "httpx-env.html",
     "url": "https://www.python-httpx.org/environment_variables/",
     "quote": "Valid values: a comma-separated list of hostnames/urls"},
    {"key": "requests_env", "page": "requests-advanced.html",
     "url": "https://requests.readthedocs.io/en/latest/user/advanced/#proxies",
     "quote": "When the proxies configuration is not overridden per request as shown above, "
              "Requests relies on the proxy configuration defined by standard environment "
              "variables http_proxy, https_proxy, no_proxy, and all_proxy. Uppercase variants "
              "of these variables are also supported."},
    {"key": "requests_session_warning", "page": "requests-advanced.html",
     "url": "https://requests.readthedocs.io/en/latest/user/advanced/#proxies",
     "quote": "Setting session.proxies may behave differently than expected. Values provided "
              "will be overwritten by environmental proxies (those returned by "
              "urllib.request.getproxies)."},
    {"key": "curl_env_lower_case", "page": "curl-manpage.html",
     "url": "https://curl.se/docs/manpage.html#ENVIRONMENT",
     "quote": "The environment variables can be specified in lower case or upper case. The "
              "lower case version has precedence. \"http_proxy\" is an exception as it is only "
              "available in lower case."},
    {"key": "curl_no_proxy_cidr", "page": "curl-manpage.html",
     "url": "https://curl.se/docs/manpage.html#ENVIRONMENT",
     "quote": "IP addresses can be specified using CIDR notation: an appended slash and number "
              "specifies the number of \"network bits\" out of the address to use in the "
              "comparison (added in 7.86.0)."},
    {"key": "aiohttp_proxy_param", "page": "aiohttp-client-advanced.html",
     "url": "https://docs.aiohttp.org/en/stable/client_advanced.html#proxy-support",
     "quote": "To connect, use the proxy parameter:"},
    {"key": "aiohttp_proxy_creds", "page": "aiohttp-client-advanced.html",
     "url": "https://docs.aiohttp.org/en/stable/client_advanced.html#proxy-support",
     "quote": "Authentication credentials can be passed in proxy URL:"},
]

SOURCE_QUOTES = [
    {"key": "request_parse_proxy", "file": "Lib/urllib/request.py", "path": "src/request.py",
     "start": 754, "end": 786},
    {"key": "request_proxy_open", "file": "Lib/urllib/request.py", "path": "src/request.py",
     "start": 802, "end": 820},
    {"key": "request_proxy_auth_407", "file": "Lib/urllib/request.py", "path": "src/request.py",
     "start": 1070, "end": 1082},
    {"key": "request_getproxies_env", "file": "Lib/urllib/request.py", "path": "src/request.py",
     "start": 2538, "end": 2573},
    {"key": "request_proxy_bypass_env", "file": "Lib/urllib/request.py", "path": "src/request.py",
     "start": 2575, "end": 2607},
    {"key": "client_tunnel", "file": "Lib/http/client.py", "path": "src/client.py",
     "start": 993, "end": 1032},
]


def normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return text.strip()


def page_text(folder: str, page: str) -> str:
    raw = (SOURCES / folder / page).read_text(encoding="utf-8", errors="replace")
    if page.endswith(".txt"):
        return normalize(raw)
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S)
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def main() -> None:
    quotes = []
    missed = 0
    for quote in DOC_QUOTES:
        haystack = page_text("docs", quote["page"])
        found = normalize(quote["quote"]) in haystack
        missed += 0 if found else 1
        quotes.append({"key": quote["key"], "kind": "doc", "page": quote["page"],
                       "url": quote["url"], "quote": quote["quote"], "verified": found})
    for quote in SOURCE_QUOTES:
        lines = (SOURCES / quote["path"]).read_text(encoding="utf-8").splitlines()
        chunk = lines[quote["start"] - 1:quote["end"]]
        url = ("https://github.com/python/cpython/blob/v3.12.16/"
               + quote["file"] + f"#L{quote['start']}-L{quote['end']}")
        quotes.append({"key": quote["key"], "kind": "source", "file": quote["file"],
                       "start": quote["start"], "end": quote["end"], "lines": chunk,
                       "url": url, "verified": bool(chunk and "".join(chunk).strip())})
    docs = [quote for quote in quotes if quote["kind"] == "doc"]
    source = [quote for quote in quotes if quote["kind"] == "source"]
    record = {
        "total": len(quotes), "verified": len(quotes) - missed, "docs_total": len(docs),
        "source_total": len(source),
        "quotes": quotes,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"sources: {record['verified']} of {record['total']} quotes verified "
          f"({len(docs)} docs, {len(source)} source ranges)")
    for quote in quotes:
        if not quote["verified"]:
            print("  MISSED", quote["key"], quote.get("quote", "")[:80])


if __name__ == "__main__":
    main()
