"""The saved documentation, the 10 client source quotations and the 19 manual quotations."""
from __future__ import annotations

import hashlib
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
RESULTS = ROOT / "results"

REQUIRED_KEYS = {
    "rfc_ce_means", "rfc_ce_order", "rfc_deflate", "rfc_gzip", "rfc_accept_none",
    "rfc_accept_unsupported", "curl_compressed", "curl_exit_23", "curl_exit_61",
    "nginx_gzip_off", "nginx_gzip_proxied", "nginx_gzip_types", "zlib_wbits",
    "zlib_decompressobj", "mdn_ce_order", "mdn_ce_length", "mdn_xgzip",
    "urllib3_decoders", "urllib3_decode_content",
}

REQUIRED_SOURCE_KEYS = {
    "src_requests_contentdecodingerror", "src_urllib3_gzip_decoder", "src_urllib3_flush",
    "src_urllib3_flush_decoder", "src_urllib3_unknown_decoder", "src_httpx_gzip_decoder",
    "src_aiohttp_header_compare", "src_aiohttp_deflate_only_eof", "src_httpclient_read",
    "src_httpclient_head",
}


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def test_all_quotes_verified():
    data = load("03_sources.json")
    assert data["docs_total"] == 19
    assert data["source_total"] == 10
    assert data["total"] == 29
    assert data["verified"] == 29
    assert data["missing"] == []
    assert {record["key"] for record in data["quotes"]} == REQUIRED_KEYS
    assert {record["key"] for record in data["source_quotes"]} == REQUIRED_SOURCE_KEYS
    for record in data["quotes"] + data["source_quotes"]:
        assert record["verified"] is True, record["key"]
        assert len(record["quote"]) > 20, record["key"]


def test_each_quote_sits_on_its_named_lines():
    data = load("03_sources.json")
    for record in data["quotes"] + data["source_quotes"]:
        lines = (SOURCES / record["file"]).read_text(encoding="utf-8").splitlines()
        slice_text = "\n".join(lines[record["line_start"] - 1:record["line_end"]])
        assert norm(slice_text) == record["quote"], record["key"]
        assert hashlib.sha256(slice_text.encode()).hexdigest() == record["sha256"], record["key"]
        if "file_sha256" in record:
            assert hashlib.sha256((SOURCES / record["file"]).read_bytes()).hexdigest() \
                == record["file_sha256"], record["key"]


def test_source_quotes_are_installed_package_lines():
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    recorded = {entry["file"]: entry for entry in manifest["files"]}
    assert len(recorded) == 6
    for entry in manifest["files"]:
        path = ROOT / entry["file"]
        assert path.exists(), entry["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], entry["file"]
    data = load("03_sources.json")
    for record in data["source_quotes"]:
        entry = recorded["sources/" + record["file"]]
        assert record["file_sha256"] == entry["sha256"], record["key"]
        assert record["file"].startswith("clients/"), record["key"]
    urllib = next(e for e in manifest["files"] if e["relative"] == "urllib/request.py")
    assert urllib["mentions_content_encoding"] == 0 and urllib["mentions_gzip"] == 0
    http_client = next(e for e in manifest["files"] if e["relative"] == "http/client.py")
    assert http_client["mentions_content_encoding"] == 1


def test_the_quotes_say_what_the_article_cites():
    data = load("03_sources.json")
    quotes = {record["key"]: record["quote"] for record in data["quotes"]}
    assert "what decoding mechanisms have to be applied" in quotes["rfc_ce_means"]
    assert "in the order in which" in quotes["rfc_ce_order"]
    assert "SHOULD NOT be included" in quotes["rfc_ce_order"]
    assert "Note:" in quotes["rfc_deflate"] and "without the zlib wrapper" in quotes["rfc_deflate"]
    assert 'equivalent to "gzip"' in quotes["rfc_gzip"]
    assert "If no Accept-Encoding header field is in the request" in quotes["rfc_accept_none"]
    assert "SHOULD send a response without any content coding" in quotes["rfc_accept_unsupported"]
    assert "automatically decompress the content" in quotes["curl_compressed"]
    assert "unsupported encoding, curl reports an error" in quotes["curl_compressed"]
    assert "Write error." in quotes["curl_exit_23"]
    assert "Unrecognized transfer encoding." in quotes["curl_exit_61"]
    assert "gzip off;" in quotes["nginx_gzip_off"]
    assert "via" in quotes["nginx_gzip_proxied"].lower()
    assert "always compressed" in quotes["nginx_gzip_types"]
    assert "gzip header" in quotes["zlib_wbits"] and "zlib or gzip format" in quotes["zlib_wbits"]
    assert "decompression object" in quotes["zlib_decompressobj"]
    assert "order in which they have been applied" in quotes["mdn_ce_order"]
    assert "encoded form of the data" in quotes["mdn_ce_length"]
    assert "x-gzip as an alias" in quotes["mdn_xgzip"]
    assert "CONTENT_DECODERS" in quotes["urllib3_decoders"]
    assert "content-encoding" in quotes["urllib3_decode_content"].lower()


def test_client_source_quotes_say_what_the_article_cites():
    data = load("03_sources.json")
    quotes = {record["key"]: record["quote"] for record in data["source_quotes"]}
    assert "raise ContentDecodingError(e)" in quotes["src_requests_contentdecodingerror"]
    assert "zlib.decompressobj(16 + zlib.MAX_WBITS)" in quotes["src_urllib3_gzip_decoder"]
    assert "return self._obj.flush()" in quotes["src_urllib3_flush"]
    assert "_flush_decoder" in quotes["src_urllib3_flush_decoder"]
    assert "return DeflateDecoder()" in quotes["src_urllib3_unknown_decoder"]
    assert "zlib.MAX_WBITS | 16" in quotes["src_httpx_gzip_decoder"]
    assert '{"gzip", "deflate", "br", "zstd"}' in quotes["src_aiohttp_header_compare"]
    assert 'self.encoding == "deflate" and not self.decompressor.eof' in quotes["src_aiohttp_deflate_only_eof"]
    assert "self._safe_read(self.length)" in quotes["src_httpclient_read"]
    assert 'if self._method == "HEAD"' in quotes["src_httpclient_head"]
    for key in ("src_urllib3_flush", "src_httpx_gzip_decoder", "src_httpclient_read"):
        assert ".eof" not in quotes[key], key


def test_downloaded_sources_match_their_recorded_hashes():
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    recorded = {entry["file"]: entry for entry in downloads["files"]}
    for name, entry in recorded.items():
        path = SOURCES / name
        assert path.exists(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], name
    for needed in ("rfc9110.txt", "curl-manpage.html", "curl-manpage.txt", "nginx-gzip.html",
                   "nginx-gzip.txt", "python-zlib.html", "python-zlib.txt",
                   "mdn-content-encoding.html", "mdn-content-encoding.txt",
                   "urllib3-response.html", "urllib3-response.txt"):
        assert needed in recorded, needed
    urls = {entry["file"]: entry["url"] for entry in downloads["files"]}
    assert urls["rfc9110.txt"] == "https://www.rfc-editor.org/rfc/rfc9110.txt"
    assert urls["curl-manpage.html"] == "https://curl.se/docs/manpage.html"
    assert urls["nginx-gzip.html"] == "https://nginx.org/en/docs/http/ngx_http_gzip_module.html"
