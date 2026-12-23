"""Verify every quotation (documentation pages and installed sources) against its saved text.

    python3 probes/07_sources.py     # writes results/07_sources.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "07_sources.json"


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


QUOTES = [
    {"key": "gunicorn_line", "file": "gunicorn-settings.txt", "start": 2299, "end": 2309,
     "page": "gunicorn settings, limit_request_line",
     "must": "Value is a number from 0 (unlimited) to 8190"},
    {"key": "gunicorn_fields", "file": "gunicorn-settings.txt", "start": 2336, "end": 2337,
     "page": "gunicorn settings, limit_request_fields",
     "must": "By default this value is 100 and can't be larger than 32768"},
    {"key": "gunicorn_field_size", "file": "gunicorn-settings.txt", "start": 2357, "end": 2358,
     "page": "gunicorn settings, limit_request_field_size",
     "must": "Setting it to 0 will allow unlimited header field sizes"},
    {"key": "uvicorn_http", "file": "uvicorn-settings.txt", "start": 436, "end": 446,
     "page": "uvicorn settings, --http",
     "must": "The httptools implementation provides greater performance"},
    {"key": "uvicorn_h11max", "file": "uvicorn-settings.txt", "start": 546, "end": 553,
     "page": "uvicorn settings, --h11-max-incomplete-event-size",
     "must": "maximum number of bytes to buffer of an incomplete event"},
    {"key": "aiohttp_sizes", "file": "aiohttp-web-reference.txt", "start": 11565,
     "end": 11589,
     "page": "aiohttp web reference, RequestHandler",
     "must": "Optional maximum header combined name and value size. Default: 8190"},
    {"key": "h11_max_incomplete", "file": "h11-api.txt", "start": 2140, "end": 2151,
     "page": "h11 API, the Connection object",
     "must": "The maximum number of bytes we’re willing to buffer of an incomplete event"},
    {"key": "rfc431", "file": "rfc6585.txt", "start": 177, "end": 184,
     "page": "RFC 6585 section 5, 431 Request Header Fields Too Large",
     "must": "The 431 status code indicates that the server is unwilling to process"},
    {"key": "rfc431_not_required", "file": "rfc6585.txt", "start": 306, "end": 308,
     "page": "RFC 6585 section 7.3, 431 Request Header Fields Too Large",
     "must": "Servers are not required to use the 431 status code"},
    {"key": "rfc414", "file": "rfc9110.txt", "start": 7722, "end": 7730,
     "page": "RFC 9110 section 15.5.15, 414 URI Too Long",
     "must": "The 414 (URI Too Long) status code indicates that the server is refusing"},
]

SOURCE_QUOTES = [
    {"key": "src_gunicorn_consts", "file": "clients/gunicorn_message.py", "start": 123,
     "end": 125, "page": "gunicorn 27.0.1, http/message.py",
     "must": "MAX_REQUEST_LINE = 8190"},
    {"key": "src_gunicorn_field_reset", "file": "clients/gunicorn_message.py", "start": 315,
     "end": 317, "page": "gunicorn 27.0.1, http/message.py",
     "must": "self.limit_request_field_size = DEFAULT_MAX_HEADERFIELD_SIZE"},
    {"key": "src_gunicorn_line_clamp", "file": "clients/gunicorn_message.py", "start": 513,
     "end": 515, "page": "gunicorn 27.0.1, http/message.py",
     "must": "self.limit_request_line = MAX_REQUEST_LINE"},
    {"key": "src_gunicorn_line_zero", "file": "clients/gunicorn_message.py", "start": 511,
     "end": 512, "page": "gunicorn 27.0.1, http/message.py",
     "must": "1024 * 1024"},
    {"key": "src_gunicorn_414", "file": "clients/gunicorn_worker_base.py", "start": 243,
     "end": 246, "page": "gunicorn 27.0.1, workers/base.py",
     "must": "status_int = 414"},
    {"key": "src_gunicorn_431", "file": "clients/gunicorn_worker_base.py", "start": 251,
     "end": 254, "page": "gunicorn 27.0.1, workers/base.py",
     "must": "status_int = 431"},
    {"key": "src_gunicorn_config_line", "file": "clients/gunicorn_config.py", "start": 985,
     "end": 986, "page": "gunicorn 27.0.1, config.py",
     "must": "from 0 (unlimited) to 8190"},
    {"key": "src_h11_default", "file": "clients/h11_connection.py", "start": 69, "end": 69,
     "page": "h11 0.16.0, _connection.py",
     "must": "DEFAULT_MAX_INCOMPLETE_EVENT_SIZE = 16 * 1024"},
    {"key": "src_h11_check", "file": "clients/h11_connection.py", "start": 484, "end": 491,
     "page": "h11 0.16.0, _connection.py",
     "must": "Receive buffer too long"},
    {"key": "src_uvicorn_400", "file": "clients/uvicorn_h11_impl.py", "start": 179, "end": 185,
     "page": "uvicorn 0.54.0, protocols/http/h11_impl.py",
     "must": "Invalid HTTP request received."},
    {"key": "src_uvicorn_auto", "file": "clients/uvicorn_auto.py", "start": 6, "end": 15,
     "page": "uvicorn 0.54.0, protocols/http/auto.py",
     "must": "AutoHTTPProtocol = H11Protocol"},
    {"key": "src_aiohttp_defaults", "file": "clients/aiohttp_web_protocol.py", "start": 189,
     "end": 191, "page": "aiohttp 3.14.5, web_protocol.py",
     "must": "max_headers: int = 128"},
    {"key": "src_aiohttp_field", "file": "clients/aiohttp_http_parser.py", "start": 228,
     "end": 234, "page": "aiohttp 3.14.5, http_parser.py",
     "must": "header_length > self.max_field_size"},
    {"key": "src_aiohttp_count", "file": "clients/aiohttp_http_parser.py", "start": 411,
     "end": 412, "page": "aiohttp 3.14.5, http_parser.py",
     "must": "Too many headers received"},
    {"key": "src_aiohttp_message", "file": "clients/aiohttp_http_exceptions.py", "start": 87,
     "end": 87, "page": "aiohttp 3.14.5, http_exceptions.py",
     "must": "Got more than {limit} bytes when reading"},
    {"key": "src_http_line", "file": "clients/http_server.py", "start": 408, "end": 413,
     "page": "CPython 3.12.16, http/server.py",
     "must": "len(self.raw_requestline) > 65536"},
    {"key": "src_http_431", "file": "clients/http_server.py", "start": 352, "end": 363,
     "page": "CPython 3.12.16, http/server.py",
     "must": "Line too long"},
    {"key": "src_httpclient_max", "file": "clients/http_client.py", "start": 111, "end": 112,
     "page": "CPython 3.12.16, http/client.py",
     "must": "_MAXLINE = 65536"},
    {"key": "src_httpclient_check", "file": "clients/http_client.py", "start": 233, "end": 239,
     "page": "CPython 3.12.16, http/client.py",
     "must": "got more than %d headers"},
]


def verify_quotes(specs: list[dict], base: pathlib.Path) -> tuple[list[dict], list[str]]:
    records = []
    missing = []
    for spec in specs:
        path = base / spec["file"]
        lines = path.read_text(encoding="utf-8").split("\n")
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and spec["must"] in quote
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "must": spec["must"], "lines": [line.rstrip("\n") for line in slice_lines],
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def check_manifest() -> list[str]:
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for entry in manifest["files"]:
        path = SOURCES / "clients" / entry["relative"]
        if not path.exists():
            problems.append(f"missing source copy {entry['relative']}")
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            problems.append(f"{entry['relative']} sha256 changed")
    return problems


def main() -> None:
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    quotes, missing = verify_quotes(QUOTES, SOURCES)
    source_quotes, missing_source = verify_quotes(SOURCE_QUOTES, SOURCES)
    missing += missing_source + check_manifest()
    verified = sum(1 for record in quotes + source_quotes if record["verified"])
    total = len(quotes) + len(source_quotes)
    payload = {"verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": total,
               "verified": verified, "missing": missing,
               "docs_total": len(quotes), "source_total": len(source_quotes),
               "quotes": quotes, "source_quotes": source_quotes, "downloads": downloads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"quotes verified: {verified}/{total} (docs {len(quotes)}, source {len(source_quotes)});"
          f" missing: {missing}")
    for record in quotes + source_quotes:
        print(f"  {record['key']:26} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file'].split('/')[-1]}:{record['line_start']}-{record['line_end']} "
              f"{record['quote'][:90]}")


if __name__ == "__main__":
    main()
