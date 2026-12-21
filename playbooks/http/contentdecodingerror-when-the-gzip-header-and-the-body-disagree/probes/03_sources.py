"""Verify every quotation (manual pages and installed client source) against its saved text.

    python3 probes/03_sources.py     # writes results/03_sources.json

The documentation pages were fetched once (sources/downloads.json keeps the URL and sha256 of
both the download and the text extracted from it). The client sources are verbatim copies of
the installed packages (sources/clients/manifest.json keeps package, version, path and sha256).
This probe checks that each quoted passage is still on the saved lines it names.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "03_sources.json"


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


QUOTES = [
    {"key": "rfc_ce_means", "file": "rfc9110.txt", "start": 3045, "end": 3051,
     "page": "RFC 9110, section 8.4 Content-Encoding"},
    {"key": "rfc_ce_order", "file": "rfc9110.txt", "start": 3059, "end": 3064,
     "page": "RFC 9110, section 8.4 Content-Encoding"},
    {"key": "rfc_deflate", "file": "rfc9110.txt", "start": 3121, "end": 3126,
     "page": "RFC 9110, section 8.4.1.2 Deflate Coding"},
    {"key": "rfc_gzip", "file": "rfc9110.txt", "start": 3130, "end": 3133,
     "page": "RFC 9110, section 8.4.1.3 Gzip Coding"},
    {"key": "rfc_accept_none", "file": "rfc9110.txt", "start": 5560, "end": 5561,
     "page": "RFC 9110, section 12.5.3 Accept-Encoding"},
    {"key": "rfc_accept_unsupported", "file": "rfc9110.txt", "start": 5579, "end": 5585,
     "page": "RFC 9110, section 12.5.3 Accept-Encoding"},
    {"key": "curl_compressed", "file": "curl-manpage.txt", "start": 568, "end": 571,
     "page": "curl manual, --compressed"},
    {"key": "curl_exit_23", "file": "curl-manpage.txt", "start": 3461, "end": 3462,
     "page": "curl manual, Exit codes"},
    {"key": "curl_exit_61", "file": "curl-manpage.txt", "start": 3519, "end": 3520,
     "page": "curl manual, Exit codes"},
    {"key": "nginx_gzip_off", "file": "nginx-gzip.txt", "start": 52, "end": 57,
     "page": "nginx ngx_http_gzip_module, gzip"},
    {"key": "nginx_gzip_proxied", "file": "nginx-gzip.txt", "start": 123, "end": 126,
     "page": "nginx ngx_http_gzip_module, gzip_proxied"},
    {"key": "nginx_gzip_types", "file": "nginx-gzip.txt", "start": 163, "end": 166,
     "page": "nginx ngx_http_gzip_module, gzip_types"},
    {"key": "zlib_wbits", "file": "python-zlib.txt", "start": 173, "end": 178,
     "page": "Python documentation, zlib.decompress, wbits"},
    {"key": "zlib_decompressobj", "file": "python-zlib.txt", "start": 189, "end": 191,
     "page": "Python documentation, zlib.decompressobj"},
    {"key": "mdn_ce_order", "file": "mdn-content-encoding.txt", "start": 257, "end": 258,
     "page": "MDN, Content-Encoding header"},
    {"key": "mdn_ce_length", "file": "mdn-content-encoding.txt", "start": 263, "end": 263,
     "page": "MDN, Content-Encoding header"},
    {"key": "mdn_xgzip", "file": "mdn-content-encoding.txt", "start": 297, "end": 297,
     "page": "MDN, Content-Encoding header, gzip"},
    {"key": "urllib3_decoders", "file": "urllib3-response.txt", "start": 56, "end": 56,
     "page": "urllib3 documentation, BaseHTTPResponse"},
    {"key": "urllib3_decode_content", "file": "urllib3-response.txt", "start": 155, "end": 156,
     "page": "urllib3 documentation, HTTPResponse parameters"},
]


# Installed client sources (verbatim copies in sources/clients/), quoted line by line.
SOURCE_QUOTES = [
    {"key": "src_requests_contentdecodingerror", "file": "clients/requests-2.34.2/models.py",
     "start": 933, "end": 941, "page": "requests 2.34.2, requests/models.py, iter_content"},
    {"key": "src_urllib3_gzip_decoder", "file": "clients/urllib3-2.8.0/response.py",
     "start": 147, "end": 149, "page": "urllib3 2.8.0, urllib3/response.py, GzipDecoder"},
    {"key": "src_urllib3_flush", "file": "clients/urllib3-2.8.0/response.py",
     "start": 207, "end": 208, "page": "urllib3 2.8.0, urllib3/response.py, GzipDecoder.flush"},
    {"key": "src_urllib3_flush_decoder", "file": "clients/urllib3-2.8.0/response.py",
     "start": 679, "end": 686, "page": "urllib3 2.8.0, urllib3/response.py, _flush_decoder"},
    {"key": "src_urllib3_unknown_decoder", "file": "clients/urllib3-2.8.0/response.py",
     "start": 378, "end": 387, "page": "urllib3 2.8.0, urllib3/response.py, _get_decoder"},
    {"key": "src_httpx_gzip_decoder", "file": "clients/httpx-0.28.1/_decoders.py",
     "start": 93, "end": 105, "page": "httpx 0.28.1, httpx/_decoders.py, GZipDecoder"},
    {"key": "src_aiohttp_header_compare", "file": "clients/aiohttp-3.14.5/http_parser.py",
     "start": 652, "end": 656, "page": "aiohttp 3.14.5, aiohttp/http_parser.py, Content-Encoding"},
    {"key": "src_aiohttp_deflate_only_eof", "file": "clients/aiohttp-3.14.5/http_parser.py",
     "start": 1265, "end": 1274, "page": "aiohttp 3.14.5, aiohttp/http_parser.py, DeflateBuffer.feed_eof"},
    {"key": "src_httpclient_read", "file": "clients/cpython-3.12.16/http_client.py",
     "start": 502, "end": 515, "page": "CPython 3.12.16, http/client.py, HTTPResponse.read"},
    {"key": "src_httpclient_head", "file": "clients/cpython-3.12.16/http_client.py",
     "start": 483, "end": 488, "page": "CPython 3.12.16, http/client.py, HTTPResponse.read (HEAD)"},
]


def verify_quotes(specs: list[dict], base: pathlib.Path) -> tuple[list[dict], list[str]]:
    records = []
    missing = []
    for spec in specs:
        path = base / spec["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and len(quote) > 10
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "lines": [line.strip("\n") for line in slice_lines],
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def check_manifest() -> list[str]:
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for entry in manifest["files"]:
        path = SOURCES.parent / entry["file"]
        if not path.exists():
            problems.append(f"missing client source copy {entry['file']}")
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            problems.append(f"{entry['file']} sha256 changed: {digest} != {entry['sha256']}")
    return problems


def main() -> None:
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    quotes, missing = verify_quotes(QUOTES, SOURCES)
    source_quotes, missing_source = verify_quotes(SOURCE_QUOTES, SOURCES)
    manifest_problems = check_manifest()
    missing += missing_source + manifest_problems
    verified = sum(1 for record in quotes + source_quotes if record["verified"])
    total = len(quotes) + len(source_quotes)
    payload = {"verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": total,
               "verified": verified, "missing": missing,
               "docs_total": len(quotes), "source_total": len(source_quotes),
               "quotes": quotes, "source_quotes": source_quotes,
               "downloads": downloads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"quotes verified: {verified}/{total} (docs {len(quotes)}, source {len(source_quotes)}); "
          f"missing: {missing}")
    for record in quotes + source_quotes:
        print(f"  {record['key']:32} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file']}:{record['line_start']}-{record['line_end']} "
              f"{record['quote'][:70]}")


if __name__ == "__main__":
    main()
