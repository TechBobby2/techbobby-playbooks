#!/usr/bin/env python3
"""Verify every documentation passage and source line range quoted on the page."""
from __future__ import annotations

import html
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "06_sources.json"


def clean_text(name: str) -> str:
    text = (SOURCES / name).read_text(encoding="utf-8", errors="replace")
    if name.endswith(".html"):
        text = re.sub(r"<script.*?</script>", " ", text, flags=re.S)
        text = re.sub(r"<style.*?</style>", " ", text, flags=re.S)
        text = re.sub(r"<[^>]+>", " ", text)
        text = html.unescape(text)
    else:
        # RFC plain text marks notes with a bar in the left margin; the rendered page hides it.
        text = re.sub(r"\s*\|\s*", " ", text)
    return re.sub(r"\s+", " ", text)


DOCS = [
    ("rfc9110_301_note", "RFC 9110 §15.4.2", "rfc9110.txt",
     "For historical reasons, a user agent MAY change the request method from POST to GET "
     "for the subsequent request. If this behavior is undesired, the 308 (Permanent "
     "Redirect) status code can be used instead."),
    ("rfc9110_301_cacheable", "RFC 9110 §15.4.2", "rfc9110.txt",
     "A 301 response is heuristically cacheable; i.e., unless otherwise indicated by the "
     "method definition or explicit cache controls (see Section 4.2.2 of [CACHING])."),
    ("rfc9110_302_note", "RFC 9110 §15.4.3", "rfc9110.txt",
     "For historical reasons, a user agent MAY change the request method from POST to GET "
     "for the subsequent request. If this behavior is undesired, the 307 (Temporary "
     "Redirect) status code can be used instead."),
    ("rfc9110_303_any", "RFC 9110 §15.4.4", "rfc9110.txt",
     "This status code is applicable to any HTTP method."),
    ("rfc9110_303_equiv", "RFC 9110 §15.4.4", "rfc9110.txt",
     "Note that the new URI in the Location header field is not considered equivalent to "
     "the target URI."),
    ("rfc9110_307_must_not", "RFC 9110 §15.4.8", "rfc9110.txt",
     "The 307 (Temporary Redirect) status code indicates that the target resource resides "
     "temporarily under a different URI and the user agent MUST NOT change the request "
     "method if it performs an automatic redirection to that URI."),
    ("rfc9110_308_cacheable", "RFC 9110 §15.4.9", "rfc9110.txt",
     "A 308 response is heuristically cacheable; i.e., unless otherwise indicated by the "
     "method definition or explicit cache controls (see Section 4.2.2 of [CACHING])."),
    ("rfc9110_location", "RFC 9110 §10.2.2", "rfc9110.txt",
     "For 3xx (Redirection) responses, the Location value refers to the preferred target "
     "resource for automatically redirecting the request."),
    ("rfc9111_store", "RFC 9111 §3", "rfc9111.txt",
     "a status code that is defined as heuristically cacheable (see Section 4.2.2)."),
    ("rfc6265_port", "RFC 6265 §8.5", "rfc6265.txt",
     "Cookies do not provide isolation by port. If a cookie is readable by a service "
     "running on one port, the cookie is also readable by a service running on another "
     "port of the same server."),
    ("fetch_20", "Fetch Standard, HTTP-redirect fetch", "fetch_spec.html",
     "redirect count is 20, then return a network error",
     "If request’s redirect count is 20, then return a network error."),
    ("requests_docs_30", "requests 2.34 API, Session.max_redirects", "requests_api.html",
     "This defaults to requests.models.DEFAULT_REDIRECT_LIMIT, which is 30."),
    ("httpx_docs_max", "httpx 0.28 API, Client", "httpx_api.html",
     "max_redirects - (optional) The maximum number of redirect responses that should be "
     "followed."),
    ("aiohttp_docs_max", "aiohttp 3.14 Client reference", "aiohttp_client_reference.html",
     "max_redirects ( int ) – Maximum number of redirects to follow."),
    ("curl_max", "curl 8.14 manual, --max-redirs", "curl_manpage.html",
     "By default the limit is set to 50 redirects."),
    ("curl_post", "curl 8.14 manual, --location", "curl_manpage.html",
     "When curl follows a redirect and if the request is a POST, it sends the following "
     "request with a GET if the HTTP response was 301, 302, or 303."),
    ("curl_47", "curl 8.14 manual, exit codes", "curl_manpage.html",
     "47 Too many redirects. When following redirects, curl hit the maximum amount."),
]

SOURCE_QUOTES = [
    ("urllib_const", "CPython 3.12.16 Lib/urllib/request.py", "src/urllib_request.py", 644, 647,
     "max_redirections = 10"),
    ("urllib_cond", "CPython 3.12.16 Lib/urllib/request.py", "src/urllib_request.py", 659, 662,
     'or code in (301, 302, 303) and m == "POST"'),
    ("urllib_headers", "CPython 3.12.16 Lib/urllib/request.py", "src/urllib_request.py", 675, 681,
     "CONTENT_HEADERS = (\"content-length\", \"content-type\")"),
    ("urllib_loop", "CPython 3.12.16 Lib/urllib/request.py", "src/urllib_request.py", 730, 735,
     "self.inf_msg + msg, headers, fp"),
    ("urllib_msg", "CPython 3.12.16 Lib/urllib/request.py", "src/urllib_request.py", 749, 751,
     "lead to an infinite loop."),
    ("requests_limit", "requests 2.34.2 requests/models.py", "src/requests_models.py", 104, 104,
     "DEFAULT_REDIRECT_LIMIT: int = 30"),
    ("requests_raise", "requests 2.34.2 requests/sessions.py", "src/requests_sessions.py", 216, 219,
     'f"Exceeded {self.max_redirects} redirects."'),
    ("requests_method", "requests 2.34.2 requests/sessions.py", "src/requests_sessions.py", 379, 390,
     "This bizarre behaviour is explained in Issue 1704."),
    ("requests_auth", "requests 2.34.2 requests/sessions.py", "src/requests_sessions.py", 324, 327,
     'del headers["Authorization"]'),
    ("requests_cookie", "requests 2.34.2 requests/sessions.py", "src/requests_sessions.py", 260, 269,
     'headers.pop("Cookie", None)'),
    ("httpx_default", "httpx 0.28.1 httpx/_config.py", "src/httpx_config.py", 248, 248,
     "DEFAULT_MAX_REDIRECTS = 20"),
    ("httpx_raise", "httpx 0.28.1 httpx/_client.py", "src/httpx_client.py", 971, 974,
     "Exceeded maximum allowed redirects."),
    ("httpx_method", "httpx 0.28.1 httpx/_client.py", "src/httpx_client.py", 502, 513,
     "If a POST is responded to with a 301, turn it into a GET."),
    ("httpx_cookie", "httpx 0.28.1 httpx/_client.py", "src/httpx_client.py", 484, 489,
     "cookies = Cookies(self.cookies)"),
    ("aiohttp_limit", "aiohttp 3.14.5 aiohttp/client.py", "src/aiohttp_client.py", 943, 951,
     "if max_redirects and redirects >= max_redirects:"),
    ("aiohttp_method", "aiohttp 3.14.5 aiohttp/client.py", "src/aiohttp_client.py", 953, 959,
     "method = hdrs.METH_GET"),
    ("chromium_kmax", "Chromium 159.0.8154.6 net/url_request/url_request.h",
     "src/chromium_url_request.h", 107, 110,
     "static constexpr int kMaxRedirects = 20;"),
    ("chromium_decrement", "Chromium 159.0.8154.6 net/url_request/url_request.cc",
     "src/chromium_url_request.cc", 1143, 1146, "--redirect_limit_;"),
    ("chromium_err", "Chromium 159.0.8154.6 net/url_request/url_request_job.cc",
     "src/chromium_url_request_job.cc", 719, 723, "return ERR_TOO_MANY_REDIRECTS;"),
    ("chromium_nav_init", "Chromium 159.0.8154.6 content/browser/loader/"
     "navigation_url_loader_impl.h", "src/chromium_navigation_url_loader_impl.h", 321, 321,
     "int redirect_limit_ = net::URLRequest::kMaxRedirects;"),
    ("chromium_nav_err", "Chromium 159.0.8154.6 content/browser/loader/"
     "navigation_url_loader_impl.cc", "src/chromium_navigation_url_loader_impl.cc", 1632, 1637,
     "} else if (--redirect_limit_ == 0) {"),
]


def main() -> None:
    quotes = []
    missing = []
    for entry in DOCS:
        key, page, name, must = entry[:4]
        shown = entry[4] if len(entry) > 4 else must
        text = clean_text(name)
        found = must in text
        quotes.append({"key": key, "page": page, "file": name, "must": must,
                       "quote": shown, "found": found})
        if not found:
            missing.append({"key": key, "kind": "doc"})
    source_quotes = []
    for key, page, rel, start, end, must in SOURCE_QUOTES:
        lines = (SOURCES / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start - 1:end]
        joined = "\n".join(chunk)
        found = must in joined
        source_quotes.append({"key": key, "page": page, "file": rel, "start": start,
                              "end": end, "must": must, "lines": chunk, "found": found})
        if not found:
            missing.append({"key": key, "kind": "source"})
    record = {"total": len(DOCS) + len(SOURCE_QUOTES),
              "verified": len(DOCS) + len(SOURCE_QUOTES) - len(missing),
              "docs_total": len(DOCS), "source_total": len(SOURCE_QUOTES),
              "missing": missing, "quotes": quotes, "source_quotes": source_quotes}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(DOCS)}, source {len(SOURCE_QUOTES)}, missing {missing}")
    for row in quotes + source_quotes:
        if not row["found"]:
            print("MISSING:", row["key"])


if __name__ == "__main__":
    main()
