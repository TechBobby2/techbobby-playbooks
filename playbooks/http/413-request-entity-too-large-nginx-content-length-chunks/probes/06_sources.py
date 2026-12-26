"""Verify every quotation against the saved documentation pages and source files.

    python3 probes/06_sources.py    # reads sources/ -> results/06_sources.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "06_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


DOC_QUOTES = [
    {"key": "doc_nginx_limit", "file": "nginx_core.txt",
     "page": "nginx 1.26 ngx_http_core_module — client_max_body_size",
     "must": "Sets the maximum allowed size of the client request body. If the size in a "
             "request exceeds the configured value, the 413 (Request Entity Too Large) error "
             "is returned to the client."},
    {"key": "doc_nginx_zero", "file": "nginx_core.txt",
     "page": "nginx 1.26 ngx_http_core_module — client_max_body_size",
     "must": "Setting size to 0 disables checking of client request body size."},
    {"key": "doc_nginx_tempfile", "file": "nginx_core.txt",
     "page": "nginx 1.26 ngx_http_core_module — client_body_buffer_size",
     "must": "In case the request body is larger than the buffer, the whole body or only its "
             "part is written to a temporary file"},
    {"key": "doc_rfc_413", "file": "rfc9110.txt",
     "page": "RFC 9110 — 15.5.14. 413 Content Too Large",
     "must": "The 413 (Content Too Large) status code indicates that the server is refusing "
             "to process a request because the request content is larger than the server is "
             "willing or able to process."},
    {"key": "doc_rfc_close", "file": "rfc9110.txt",
     "page": "RFC 9110 — 15.5.14. 413 Content Too Large",
     "must": "The server MAY terminate the request, if the protocol version in use allows it; "
             "otherwise, the server MAY close the connection."},
    {"key": "doc_aiohttp_exception", "file": "aiohttp_web_reference.txt",
     "page": "aiohttp 3.14 web reference — Application.make_handler()",
     "must": "client_max_size – client’s maximum size in a request, in bytes. If a POST "
             "request exceeds this value, it raises an HTTPRequestEntityTooLarge exception."},
    {"key": "doc_aiohttp_default", "file": "aiohttp_web_reference.txt",
     "page": "aiohttp 3.14 web reference — Application.make_handler()",
     "must": "client_max_size = 1024**2"},
    {"key": "doc_cloudflare_limit", "file": "cloudflare_413.txt",
     "page": "Cloudflare Support — Error 413",
     "must": "For incoming requests to a domain proxied through Cloudflare, the upload limit "
             "depends on the domain's plan. Requests exceeding this limit receive a 413 "
             "Request Entity Too Large error."},
    {"key": "doc_cloudflare_table", "file": "cloudflare_413.txt",
     "page": "Cloudflare Support — Error 413",
     "must": "Max upload size 100 MB 100 MB 200 MB Up to 5 GB"},
    {"key": "doc_cloudflare_mitigate", "file": "cloudflare_413.txt",
     "page": "Cloudflare Support — Error 413",
     "must": "For uploads to a proxied domain, use smaller, separate requests if your "
             "application supports them"},
]

SOURCE_QUOTES = [
    {"key": "src_nginx_default", "file": "src/nginx_ngx_http_core_module.c", "start": 3786,
     "end": 3787,
     "page": "nginx 1.26.3, src/http/ngx_http_core_module.c, client_max_body_size default",
     "must": "1 * 1024 * 1024"},
    {"key": "src_nginx_buffer_default", "file": "src/nginx_ngx_http_core_module.c",
     "start": 3788, "end": 3790,
     "page": "nginx 1.26.3, src/http/ngx_http_core_module.c, client_body_buffer_size default",
     "must": "(size_t) 2 * ngx_pagesize"},
    {"key": "src_nginx_cl_check", "file": "src/nginx_ngx_http_core_module.c", "start": 985,
     "end": 997,
     "page": "nginx 1.26.3, src/http/ngx_http_core_module.c, Content-Length check",
     "must": "client intended to send too large body: %O bytes"},
    {"key": "src_nginx_chunked_check", "file": "src/nginx_ngx_http_request_body.c",
     "start": 1142, "end": 1154,
     "page": "nginx 1.26.3, src/http/ngx_http_request_body.c, chunked body check",
     "must": "client intended to send too large chunked"},
    {"key": "src_nginx_413_page", "file": "src/nginx_ngx_http_special_response.c",
     "start": 196, "end": 201,
     "page": "nginx 1.26.3, src/http/ngx_http_special_response.c, 413 HTML body",
     "must": "413 Request Entity Too Large"},
    {"key": "src_aiohttp_default", "file": "src/aiohttp_web_request.py", "start": 187,
     "end": 190,
     "page": "aiohttp 3.14.5, aiohttp/web_request.py, BaseRequest.__init__ defaults",
     "must": "client_max_size: int = 1024**2"},
    {"key": "src_aiohttp_read_check", "file": "src/aiohttp_web_request.py", "start": 742,
     "end": 761,
     "page": "aiohttp 3.14.5, aiohttp/web_request.py, BaseRequest.read()",
     "must": "if body_size > self._client_max_size:"},
    {"key": "src_aiohttp_content_property", "file": "src/aiohttp_web_request.py", "start": 711,
     "end": 714,
     "page": "aiohttp 3.14.5, aiohttp/web_request.py, BaseRequest.content",
     "must": "Return raw payload stream."},
    {"key": "src_aiohttp_iter_chunked", "file": "src/aiohttp_streams.py", "start": 159,
     "end": 162,
     "page": "aiohttp 3.14.5, aiohttp/streams.py, StreamReader.iter_chunked()",
     "must": "return AsyncStreamIterator(lambda: self.read(n))"},
    {"key": "src_aiohttp_exception_text", "file": "src/aiohttp_web_exceptions.py",
     "start": 315, "end": 320,
     "page": "aiohttp 3.14.5, aiohttp/web_exceptions.py, HTTPRequestEntityTooLarge",
     "must": "Maximum request body size {max_size} exceeded."},
    {"key": "src_starlette_form_limit", "file": "src/starlette_formparsers.py", "start": 98,
     "end": 108,
     "page": "Starlette 1.10.0, starlette/formparsers.py, FormParser field limit",
     "must": "Field exceeded maximum size of"},
    {"key": "src_starlette_mp_defaults", "file": "src/starlette_formparsers.py", "start": 134,
     "end": 137,
     "page": "Starlette 1.10.0, starlette/formparsers.py, MultiPartParser defaults",
     "must": "spool_max_size = 1024 * 1024"},
    {"key": "src_starlette_part_limit", "file": "src/starlette_formparsers.py", "start": 169,
     "end": 175,
     "page": "Starlette 1.10.0, starlette/formparsers.py, text part limit",
     "must": "Part exceeded maximum size of"},
    {"key": "src_starlette_spool", "file": "src/starlette_formparsers.py", "start": 217,
     "end": 219,
     "page": "Starlette 1.10.0, starlette/formparsers.py, SpooledTemporaryFile",
     "must": "SpooledTemporaryFile(max_size=self.spool_max_size)"},
    {"key": "src_starlette_400", "file": "src/starlette_requests.py", "start": 295,
     "end": 298,
     "page": "Starlette 1.10.0, starlette/requests.py, form parse error",
     "must": "HTTPException(status_code=400, detail=exc.message)"},
    {"key": "src_gunicorn_chunked_reader", "file": "src/gunicorn_http_message.py",
     "start": 450, "end": 461,
     "page": "Gunicorn 27.0.1, gunicorn/http/message.py, set_body_reader",
     "must": "self.body = Body(ChunkedReader(self, self.unreader))"},
    {"key": "src_gunicorn_chunked_read", "file": "src/gunicorn_http_body.py", "start": 46,
     "end": 60,
     "page": "Gunicorn 27.0.1, gunicorn/http/body.py, ChunkedReader.read()",
     "must": "self.buf.write(next(self.parser))"},
    {"key": "src_gunicorn_wsgi_input", "file": "src/gunicorn_http_wsgi.py", "start": 88,
     "end": 99,
     "page": "Gunicorn 27.0.1, gunicorn/http/wsgi.py, base_environ and default_environ",
     "must": "wsgi.input_terminated"},
    {"key": "src_aiohttp_multipart_size", "file": "src/aiohttp_web_request.py", "start": 776,
     "end": 785,
     "page": "aiohttp 3.14.5, aiohttp/web_request.py, BaseRequest.multipart()",
     "must": "client_max_size=self._client_max_size,"},
    {"key": "src_aiohttp_post_check", "file": "src/aiohttp_web_request.py", "start": 806,
     "end": 817,
     "page": "aiohttp 3.14.5, aiohttp/web_request.py, BaseRequest.post() multipart branch",
     "must": "if 0 < max_size < payload.total_bytes:"},
    {"key": "src_aiohttp_part_read", "file": "src/aiohttp_multipart.py", "start": 343,
     "end": 349,
     "page": "aiohttp 3.14.5, aiohttp/multipart.py, BodyPartReader.read()",
     "must": "if len(data) > self._client_max_size:"},
    {"key": "src_aiohttp_part_read_chunk", "file": "src/aiohttp_multipart.py", "start": 359,
     "end": 376,
     "page": "aiohttp 3.14.5, aiohttp/multipart.py, BodyPartReader.read_chunk()",
     "must": "async def read_chunk(self, size: int = chunk_size)"},
    {"key": "src_aiohttp_multipart_reader", "file": "src/aiohttp_multipart.py", "start": 832,
     "end": 846,
     "page": "aiohttp 3.14.5, aiohttp/multipart.py, MultipartReader._get_part_reader()",
     "must": "client_max_size=self._client_max_size,"},
    {"key": "src_starlette_form_signature", "file": "src/starlette_requests.py",
     "start": 317, "end": 326,
     "page": "Starlette 1.10.0, starlette/requests.py, Request.form()",
     "must": "max_part_size: int = 1024 * 1024"},
    {"key": "src_fastapi_form_parse", "file": "src/fastapi_routing.py", "start": 453,
     "end": 456,
     "page": "FastAPI 0.162.7, fastapi/routing.py, body form parsing",
     "must": "body = await request.form()"},
    {"key": "src_curl_expect_threshold", "file": "src/curl_http.h", "start": 163,
     "end": 170,
     "page": "curl 8.14.1, lib/http.h, EXPECT_100_THRESHOLD",
     "must": "#define EXPECT_100_THRESHOLD (1024*1024)"},
    {"key": "src_curl_expect_add", "file": "src/curl_http.c", "start": 2322,
     "end": 2331,
     "page": "curl 8.14.1, lib/http.c, addexpect()",
     "must": "if(client_len > EXPECT_100_THRESHOLD || client_len < 0)"},
]


def verify_docs() -> tuple[list[dict], list[str]]:
    records, missing = [], []
    for spec in DOC_QUOTES:
        path = SOURCES / spec["file"]
        text = norm(path.read_text(encoding="utf-8"))
        quote = norm(spec["must"])
        ok = quote in text
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": None, "line_end": None, "quote": quote,
            "must": spec["must"], "lines": [quote],
            "sha256": hashlib.sha256(quote.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def verify_sources() -> tuple[list[dict], list[str]]:
    records, missing = [], []
    for spec in SOURCE_QUOTES:
        path = SOURCES / spec["file"]
        lines = path.read_text(encoding="utf-8").split("\n")
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and norm(spec["must"]) in quote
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


def main() -> None:
    downloads_path = SOURCES / "downloads.json"
    downloads = json.loads(downloads_path.read_text(encoding="utf-8")) if downloads_path.exists() else {}
    quotes, missing = verify_docs()
    source_quotes, missing_source = verify_sources()
    missing += missing_source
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
        print(f"  {record['key']:32} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file'].split('/')[-1]}:{record['line_start']} {record['quote'][:70]}")


if __name__ == "__main__":
    main()
