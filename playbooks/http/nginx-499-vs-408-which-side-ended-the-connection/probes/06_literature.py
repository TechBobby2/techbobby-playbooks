"""The sentences this page quotes, each pulled from the file it came from and checked to still
be there, with the line number it sits on.

Nginx's source and documentation are read from the copies in nginx-src/ and docs/, at the
release tag named in TAG: a page that cites a moving branch cannot be checked against the file
it quotes, so the tag, the file and the line travel together. The status code registry is
fetched live, because its whole point is that 499 is not in it.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

import csv
import html as htmlmod
import io
import re
import urllib.request

from measure import write

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / "nginx-src"
DOCS = ROOT / "docs"

TAG = "release-1.27.3"
SOURCE_URL = f"https://github.com/nginx/nginx/blob/{TAG}/src/http/"
DOC_URL = "https://nginx.org/en/docs/http/"
IANA_URL = ("https://www.iana.org/assignments/http-status-codes/"
            "http-status-codes-1.csv")
RFC_URL = "https://www.rfc-editor.org/rfc/rfc9110.txt"
RFC_9112_URL = "https://www.rfc-editor.org/rfc/rfc9112.txt"


def line_of(path: pathlib.Path, needle: str) -> int:
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(),
                                    start=1):
        if needle in line:
            return number
    raise SystemExit(f"{needle!r} is not in {path.name}")


def block_line(path: pathlib.Path, text: str) -> int:
    """The line a quoted block starts on: every line of the quote has to be there, in order."""
    numbered = [(number, line) for number, line
                in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(),
                             start=1) if line.strip()]
    wanted = [line.strip() for line in text.splitlines() if line.strip()]
    for index in range(len(numbered) - len(wanted) + 1):
        if wanted[0] not in numbered[index][1]:
            continue
        if all(wanted[step] in numbered[index + step][1] for step in range(len(wanted))):
            return numbered[index][0]
    raise SystemExit(f"the block {wanted[0]!r} is not in {path.name}")


def line_after(path: pathlib.Path, anchor: str, needle: str, last: bool = False) -> int:
    """The first line holding needle at or after the line holding anchor (or its last use)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    hits = [number for number, line in enumerate(lines, start=1) if anchor in line]
    if not hits:
        raise SystemExit(f"{anchor!r} is not in {path.name}")
    start = hits[-1] if last else hits[0]
    for number, line in enumerate(lines, start=1):
        if number >= start and needle in line:
            return number
    raise SystemExit(f"{needle!r} is not after {anchor!r} in {path.name}")


def src_quote(path: pathlib.Path, text: str, name: str, after: str | None = None,
              last: bool = False) -> dict:
    line = (line_after(path, after, text.splitlines()[0].strip(), last) if after
            else block_line(path, text))
    lines = path.read_text(encoding="utf-8").splitlines()
    if text.splitlines()[0].strip() not in lines[line - 1]:
        raise SystemExit(f"{name}: the quoted block is not at line {line}")
    return {"quote": text, "url": f"{SOURCE_URL}{name}#L{line}", "where": name, "line": line}


def doc_section(name: str, page: str = "core.html") -> str:
    """The directive's own paragraph, flattened, from the fetched documentation page."""
    text = (DOCS / page).read_text(encoding="utf-8", errors="replace")
    start = text.find(f'<a name="{name}">')
    if start < 0:
        raise SystemExit(f"{name} is not in {page}")
    rest = text[start:]
    following = re.search(r'<a name="', rest[10:])
    body = rest[:following.start() + 10] if following else rest
    flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))
    return htmlmod.unescape(flat).strip()


def doc_quote(section: str, starts_with: str) -> str:
    """A directive's own explanation, from its first word to the end of the section."""
    index = section.find(starts_with)
    if index < 0:
        raise SystemExit(f"{starts_with!r} is not in the section")
    return section[index:].strip()


def rfc_section(number: str, name: str = "rfc9110.txt") -> str:
    text = (SRC / name).read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith(f"{number}.") and "  " in line:
            block = []
            for follow in lines[index + 1:]:
                if follow and follow[0].isdigit() and "." in follow[:7] and "  " in follow:
                    break
                block.append(follow)
            return re.sub(r"\s+", " ", " ".join(block)).strip()
    raise SystemExit(f"RFC section {number} not found")


def iana_codes() -> dict:
    with urllib.request.urlopen(IANA_URL, timeout=60) as response:
        text = response.read().decode("utf-8", "replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    codes = {row["Value"]: row["Description"] for row in rows if row.get("Value")}
    return {"count": len(codes), "has_499": "499" in codes, "has_408": "408" in codes,
            "code_408": codes.get("408"), "code_499": codes.get("499")}


def main() -> None:
    request_h = SRC / "ngx_http_request.h"
    request_c = SRC / "ngx_http_request.c"
    body_c = SRC / "ngx_http_request_body.c"
    upstream_c = SRC / "ngx_http_upstream.c"
    special_c = SRC / "ngx_http_special_response.c"
    core_c = SRC / "ngx_http_core_module.c"
    v2_c = SRC / "ngx_http_v2.c"

    quotes = {
        "header_timeout": {
            "quote": doc_quote(doc_section("client_header_timeout"), "Defines a timeout"),
            "url": f"{DOC_URL}ngx_http_core_module.html#client_header_timeout",
            "where": "nginx documentation, client_header_timeout"},
        "body_timeout": {
            "quote": doc_quote(doc_section("client_body_timeout"), "The timeout is set only"),
            "url": f"{DOC_URL}ngx_http_core_module.html#client_body_timeout",
            "where": "nginx documentation, client_body_timeout"},
        "send_timeout": {
            "quote": doc_quote(doc_section("send_timeout"), "Sets a timeout"),
            "url": f"{DOC_URL}ngx_http_core_module.html#send_timeout",
            "where": "nginx documentation, send_timeout"},
        "client_abort": {
            "quote": doc_quote(doc_section("proxy_ignore_client_abort", "proxymod.html"),
                               "Determines whether"),
            "url": f"{DOC_URL}ngx_http_proxy_module.html#proxy_ignore_client_abort",
            "where": "nginx documentation, proxy_ignore_client_abort"},
        "read_timeout": {
            "quote": doc_quote(doc_section("proxy_read_timeout", "proxymod.html"),
                               "Defines a timeout"),
            "url": f"{DOC_URL}ngx_http_proxy_module.html#proxy_read_timeout",
            "where": "nginx documentation, proxy_read_timeout"},
        "status_499": {
            "quote": "#define NGX_HTTP_CLIENT_CLOSED_REQUEST     499",
            "url": SOURCE_URL + "ngx_http_request.h",
            "where": "ngx_http_request.h",
            "line": line_of(request_h, "CLIENT_CLOSED_REQUEST     499")},
        "status_408": {
            "quote": "#define NGX_HTTP_REQUEST_TIME_OUT          408",
            "url": SOURCE_URL + "ngx_http_request.h",
            "where": "ngx_http_request.h",
            "line": line_of(request_h, "REQUEST_TIME_OUT          408")},
        "no_page": {
            "quote": ("ngx_null_string,                     "
                      "/* 499, client has closed connection */"),
            "url": SOURCE_URL + "ngx_http_special_response.c",
            "where": "ngx_http_special_response.c",
            "line": line_of(special_c, "/* 499, client has closed connection */")},
        "error_page": src_quote(core_c, "if (err->status == NGX_ERROR || err->status == 499) {",
                                "ngx_http_core_module.c"),
        "invalid_value": src_quote(
            core_c,
            'ngx_conf_log_error(NGX_LOG_EMERG, cf, 0,\n'
            '                               "invalid value \\"%V\\"", &value[i]);',
            "ngx_http_core_module.c", after="err->status == 499"),
        "upstream_abort": src_quote(
            upstream_c,
            '"client prematurely closed connection, "\n'
            '                      "so upstream connection is closed too"',
            "ngx_http_upstream.c"),
        "header_eof": src_quote(
            request_c,
            'if (n == 0) {\n'
            '        ngx_log_error(NGX_LOG_INFO, c->log, 0,\n'
            '                      "client prematurely closed connection");\n'
            '    }\n'
            '\n'
            '    if (n == 0 || n == NGX_ERROR) {\n'
            '        c->error = 1;\n'
            '        c->log->action = "reading client request headers";',
            "ngx_http_request.c"),
        "header_eof_status": src_quote(
            request_c, "ngx_http_finalize_request(r, NGX_HTTP_BAD_REQUEST);",
            "ngx_http_request.c", after='c->log->action = "reading client request headers"',
            last=True),
        "body_eof": src_quote(
            body_c,
            'if (n == 0) {\n'
            '                ngx_log_error(NGX_LOG_INFO, c->log, 0,\n'
            '                              "client prematurely closed connection");\n'
            '            }\n'
            '\n'
            '            if (n == 0 || n == NGX_ERROR) {\n'
            '                c->error = 1;\n'
            '                return NGX_HTTP_BAD_REQUEST;',
            "ngx_http_request_body.c"),
        "no_request": src_quote(
            request_c,
            'ngx_log_error(NGX_LOG_INFO, c->log, 0, "client closed connection");\n'
            '    ngx_http_close_connection(c);',
            "ngx_http_request.c"),
        "wait_timeout": src_quote(
            request_c,
            'ngx_log_error(NGX_LOG_INFO, c->log, NGX_ETIMEDOUT, "client timed out");\n'
            '        ngx_http_close_connection(c);',
            "ngx_http_request.c"),
        "writer_timeout": src_quote(request_c,
                                    "ngx_http_finalize_request(r, NGX_HTTP_REQUEST_TIME_OUT);",
                                    "ngx_http_request.c"),
        # The line that decides whether any of the codes above reach the access log.
        "terminate_rule": src_quote(
            request_c,
            'if (rc > 0 && (mr->headers_out.status == 0 || mr->connection->sent == 0)) {\n'
            '        mr->headers_out.status = rc;\n'
            '    }',
            "ngx_http_request.c"),
        "free_rule": src_quote(
            request_c,
            'if (rc > 0 && (r->headers_out.status == 0 || r->connection->sent == 0)) {\n'
            '        r->headers_out.status = rc;\n'
            '    }',
            "ngx_http_request.c", after="ngx_http_free_request(ngx_http_request_t *r", last=True),
        "sent_reset": src_quote(
            request_c,
            'c->sent = 0;\n'
            '    c->destroyed = 0;\n'
            '\n'
            '    ngx_del_timer(rev);\n'
            '\n'
            '    rev->handler = ngx_http_process_request_line;',
            "ngx_http_request.c", after="ngx_http_keepalive_handler(ngx_event_t *rev)"),
        "sending_timeout": src_quote(
            upstream_c,
            'c->log->action = "sending to client";\n'
            '\n'
            '    if (wev->timedout) {\n'
            '        c->timedout = 1;\n'
            '        ngx_connection_error(c, NGX_ETIMEDOUT, "client timed out");\n'
            '        ngx_http_upstream_finalize_request(r, u, NGX_HTTP_REQUEST_TIME_OUT);\n'
            '        return;\n'
            '    }',
            "ngx_http_upstream.c"),
        "test_reading_499": src_quote(
            request_c,
            'ngx_log_error(NGX_LOG_INFO, c->log, err,\n'
            '                  "client prematurely closed connection");\n'
            '\n'
            '    ngx_http_finalize_request(r, NGX_HTTP_CLIENT_CLOSED_REQUEST);',
            "ngx_http_request.c"),
        "h2_stream": src_quote(v2_c, '"client prematurely closed stream");',
                               "v2/ngx_http_v2.c"),        "rfc_408": {
            "quote": rfc_section("15.5.9"),
            "url": RFC_URL + "#section-15.5.9",
            "where": "RFC 9110, section 15.5.9"},
        "rfc_close": {
            "quote": rfc_section("9.6", "rfc9112.txt"),
            "url": RFC_9112_URL + "#section-9.6",
            "where": "RFC 9112, section 9.6"},
    }

    for key, row in quotes.items():
        if not row["quote"].strip():
            raise SystemExit(f"{key} has an empty quote")
        # A line number without the anchor it belongs to is a number a reader cannot check.
        if row.get("line") and "#L" not in row["url"]:
            row["url"] = f"{row['url']}#L{row['line']}"

    iana = iana_codes()
    if iana["has_499"]:
        raise SystemExit("the registry now has a 499; this page says it does not")
    record = {"quotes": quotes, "count": len(quotes), "iana": iana,
              "nginx_source": f"github.com/nginx/nginx, {TAG}", "tag": TAG,
              "source_base": SOURCE_URL,
              "fetched": {"iana": IANA_URL, "rfc": [RFC_URL, RFC_9112_URL], "docs": DOC_URL}}
    print(f"quotes: {len(quotes)} from nginx {TAG}; registry: {iana['count']} codes, "
          f"408 {iana['code_408']}, 499 {iana['code_499']}")
    for key, row in quotes.items():
        print(f"  {key:<18} line {row.get('line', '-'):<6} {row['quote'][:70]}")
    write("11_literature", record)


if __name__ == "__main__":
    main()
