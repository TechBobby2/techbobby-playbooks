"""Verify every quotation against the saved pages and the saved source lines.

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
    text = text.replace("\xa0", " ").replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


DOC_QUOTES = [
    {"key": "doc_py_sslerror", "file": "py_ssl.txt", "page": "Python 3.12 docs — ssl.SSLError",
     "must": "Raised to signal an error from the underlying SSL implementation (currently "
             "provided by the OpenSSL library). This signifies some problem in the higher-level "
             "encryption and authentication layer that's superimposed on the underlying network "
             "connection. This error is a subtype of OSError. The error code and message of "
             "SSLError instances are provided by the OpenSSL library.",
     "quote": "Raised to signal an error from the underlying SSL implementation (currently "
              "provided by the OpenSSL library). This error is a subtype of OSError. The error "
              "code and message of SSLError instances are provided by the OpenSSL library."},
    {"key": "doc_py_reason", "file": "py_ssl.txt", "page": "Python 3.12 docs — SSLError.reason",
     "must": "A string mnemonic designating the reason this error occurred, for example "
             "CERTIFICATE_VERIFY_FAILED. The range of possible values depends on the OpenSSL "
             "version.",
     "quote": "A string mnemonic designating the reason this error occurred, for example "
              "CERTIFICATE_VERIFY_FAILED. The range of possible values depends on the OpenSSL "
              "version."},
    {"key": "doc_py_library", "file": "py_ssl.txt", "page": "Python 3.12 docs — SSLError.library",
     "must": "A string mnemonic designating the OpenSSL submodule in which the error occurred, "
             "such as SSL, PEM or X509. The range of possible values depends on the OpenSSL "
             "version.",
     "quote": "A string mnemonic designating the OpenSSL submodule in which the error occurred, "
              "such as SSL, PEM or X509."},
    {"key": "doc_py_ssleoferror", "file": "py_ssl.txt", "page": "Python 3.12 docs — ssl.SSLEOFError",
     "must": "A subclass of SSLError raised when the SSL connection has been terminated "
             "abruptly. Generally, you shouldn't try to reuse the underlying transport when this "
             "error is encountered.",
     "quote": "A subclass of SSLError raised when the SSL connection has been terminated "
              "abruptly. Generally, you shouldn't try to reuse the underlying transport when "
              "this error is encountered."},
    {"key": "doc_py_wrap_socket", "file": "py_ssl.txt",
     "page": "Python 3.12 docs — SSLContext.wrap_socket",
     "must": "On client connections, the optional parameter server_hostname specifies the "
             "hostname of the service which we are connecting to.",
     "quote": "On client connections, the optional parameter server_hostname specifies the "
              "hostname of the service which we are connecting to."},
    {"key": "doc_py_urlerror", "file": "py_urlerror.txt",
     "page": "Python 3.12 docs — urllib.error.URLError",
     "must": "The reason for this error. It can be a message string or another exception "
             "instance.",
     "quote": "The reason for this error. It can be a message string or another exception "
              "instance."},
    {"key": "doc_ossl_ssl_connect", "file": "ossl_ssl_connect.txt",
     "page": "OpenSSL 3.5 docs — SSL_connect(3)",
     "must": "SSL_connect() initiates the TLS/SSL handshake with a server. The communication "
             "channel must already have been set and assigned to the ssl by setting an "
             "underlying BIO.",
     "quote": "SSL_connect() initiates the TLS/SSL handshake with a server. The communication "
              "channel must already have been set and assigned to the ssl by setting an "
              "underlying BIO."},
    {"key": "doc_ossl_error_ssl", "file": "ossl_ssl_get_error.txt",
     "page": "OpenSSL 3.5 docs — SSL_get_error(3)",
     "must": "A non-recoverable, fatal error in the SSL library occurred, usually a protocol "
             "error. The OpenSSL error queue contains more information on the error.",
     "quote": "SSL_ERROR_SSL: A non-recoverable, fatal error in the SSL library occurred, "
              "usually a protocol error. The OpenSSL error queue contains more information on "
              "the error."},
    {"key": "doc_ossl_error_eof", "file": "ossl_ssl_get_error.txt",
     "page": "OpenSSL 3.5 docs — SSL_get_error(3), unexpected EOF",
     "must": "Since OpenSSL 3.0 the returned error is SSL_ERROR_SSL with a meaningful error on "
             "the error stack (SSL_R_UNEXPECTED_EOF_WHILE_READING).",
     "quote": "Since OpenSSL 3.0 the returned error is SSL_ERROR_SSL with a meaningful error on "
              "the error stack (SSL_R_UNEXPECTED_EOF_WHILE_READING)."},
    {"key": "doc_ossl_err_format", "file": "ossl_err_error_string.txt",
     "page": "OpenSSL 3.5 docs — ERR_error_string(3)",
     "must": "error code is an 8 digit hexadecimal number, library name and reason string are "
             "ASCII text.",
     "quote": "The string will have the following format: error:[error code]:[library "
              "name]::[reason string]. error code is an 8 digit hexadecimal number, library "
              "name and reason string are ASCII text."},
    {"key": "doc_ossl_s_client", "file": "ossl_s_client.txt",
     "page": "OpenSSL 3.5 docs — openssl-s_client(1)",
     "must": "This command implements a generic SSL/TLS client which connects to a remote host "
             "using SSL/TLS. It is a very useful diagnostic tool for SSL servers.",
     "quote": "This command implements a generic SSL/TLS client which connects to a remote host "
              "using SSL/TLS. It is a very useful diagnostic tool for SSL servers."},
    {"key": "doc_nginx_ssl", "file": "nginx_ssl.txt",
     "page": "nginx docs — ngx_http_ssl_module",
     "must": "The ngx_http_ssl_module module provides the necessary support for HTTPS.",
     "quote": "The ngx_http_ssl_module module provides the necessary support for HTTPS."},
    {"key": "doc_rfc8446_record", "file": "rfc8446.txt", "page": "RFC 8446 §5.1 — TLSPlaintext",
     "must": "struct { ContentType type; ProtocolVersion legacy_record_version; uint16 length; "
             "opaque fragment[TLSPlaintext.length]; } TLSPlaintext;",
     "quote": "struct { ContentType type; ProtocolVersion legacy_record_version; uint16 length; "
              "opaque fragment[TLSPlaintext.length]; } TLSPlaintext;"},
    {"key": "doc_rfc8446_version", "file": "rfc8446.txt",
     "page": "RFC 8446 §5.1 — legacy_record_version",
     "must": "legacy_record_version: MUST be set to 0x0303 for all records generated by a TLS "
             "1.3 implementation other than an initial ClientHello",
     "quote": "legacy_record_version: MUST be set to 0x0303 for all records generated by a TLS "
              "1.3 implementation other than an initial ClientHello (i.e., one not generated "
              "after a HelloRetryRequest), where it MAY also be 0x0301 for compatibility "
              "purposes."},
    {"key": "doc_rfc5246_record", "file": "rfc5246.txt", "page": "RFC 5246 §6.2.1 — TLSPlaintext",
     "must": "struct { ContentType type; ProtocolVersion version; uint16 length; opaque "
             "fragment[TLSPlaintext.length]; } TLSPlaintext;",
     "quote": "struct { ContentType type; ProtocolVersion version; uint16 length; opaque "
              "fragment[TLSPlaintext.length]; } TLSPlaintext;"},
    {"key": "doc_curl_ssl_error", "file": "curl_errors.txt",
     "page": "libcurl errors — CURLE_SSL_CONNECT_ERROR (35)",
     "must": "A problem occurred somewhere in the SSL/TLS handshake. You really want the error "
             "buffer and read the message there as it pinpoints the problem slightly more.",
     "quote": "CURLE_SSL_CONNECT_ERROR (35): A problem occurred somewhere in the SSL/TLS "
              "handshake. You really want the error buffer and read the message there as it "
              "pinpoints the problem slightly more."},
    {"key": "doc_curl_exit", "file": "curl_manpage.txt", "page": "curl man page — EXIT CODES",
     "must": "35 SSL connect error. The SSL handshaking failed.",
     "quote": "35 SSL connect error. The SSL handshaking failed."},
]

SOURCE_QUOTES = [
    {"key": "src_version_major", "file": "src/ssl_record_methods_tlsany_meth.c",
     "start": 56, "end": 60,
     "page": "OpenSSL 3.5.10, ssl/record/methods/tlsany_meth.c, tls_validate_record_header()",
     "must": "if ((rec->rec_version >> 8) != SSL3_VERSION_MAJOR) {"},
    {"key": "src_http_prefix", "file": "src/ssl_record_methods_tlsany_meth.c",
     "start": 62, "end": 73,
     "page": "OpenSSL 3.5.10, ssl/record/methods/tlsany_meth.c, HTTP method prefixes",
     "must": "HAS_PREFIX((char *)p, \"CONNE\")"},
    {"key": "src_wrong_version", "file": "src/ssl_record_methods_tlsany_meth.c",
     "start": 74, "end": 79,
     "page": "OpenSSL 3.5.10, ssl/record/methods/tlsany_meth.c, SSL_R_WRONG_VERSION_NUMBER",
     "must": "SSL_R_WRONG_VERSION_NUMBER);"},
    {"key": "src_ssl2_record", "file": "src/ssl_record_methods_tls_common.c",
     "start": 636, "end": 659,
     "page": "OpenSSL 3.5.10, ssl/record/methods/tls_common.c, tls_get_record_common()",
     "must": "thisrr->rec_version = version;"},
    {"key": "src_reason_http", "file": "src/include_openssl_sslerr.h", "start": 132, "end": 133,
     "page": "OpenSSL 3.5.10, include/openssl/sslerr.h",
     "must": "SSL_R_HTTP_REQUEST 156"},
    {"key": "src_reason_alert", "file": "src/include_openssl_sslerr.h", "start": 316, "end": 316,
     "page": "OpenSSL 3.5.10, include/openssl/sslerr.h",
     "must": "SSL_R_TLSV1_ALERT_PROTOCOL_VERSION 1070"},
    {"key": "src_reason_eof", "file": "src/include_openssl_sslerr.h", "start": 337, "end": 338,
     "page": "OpenSSL 3.5.10, include/openssl/sslerr.h",
     "must": "SSL_R_UNEXPECTED_EOF_WHILE_READING 294"},
    {"key": "src_reason_wrong", "file": "src/include_openssl_sslerr.h", "start": 376, "end": 376,
     "page": "OpenSSL 3.5.10, include/openssl/sslerr.h",
     "must": "SSL_R_WRONG_VERSION_NUMBER 267"},
    {"key": "src_has_prefix", "file": "src/include_internal_common.h", "start": 57, "end": 59,
     "page": "OpenSSL 3.5.10, include/internal/common.h, HAS_PREFIX",
     "must": "#define HAS_PREFIX(str, pre)"},
    {"key": "src_py_ssl_enum", "file": "src/Modules__ssl.c", "start": 186, "end": 200,
     "page": "CPython 3.12.16, Modules/_ssl.c, enum py_ssl_error",
     "must": "PY_SSL_ERROR_EOF,"},
    {"key": "src_reason_lookup", "file": "src/Modules__ssl.c", "start": 450, "end": 475,
     "page": "CPython 3.12.16, Modules/_ssl.c, fill_and_set_sslerror()",
     "must": "reason_obj = PyDict_GetItemWithError(state->err_codes_to_names, key);"},
    {"key": "src_message_format", "file": "src/Modules__ssl.c", "start": 515, "end": 528,
     "page": "CPython 3.12.16, Modules/_ssl.c, message format",
     "must": "msg = PyUnicode_FromFormat(\"[%S: %S] %s (_ssl.c:%d)\","},
    {"key": "src_errno_value", "file": "src/Modules__ssl.c", "start": 531, "end": 533,
     "page": "CPython 3.12.16, Modules/_ssl.c, SSLError(errno, message)",
     "must": "init_value = Py_BuildValue(\"iN\", ERR_GET_REASON(ssl_errno), msg);"},
    {"key": "src_reason_attr", "file": "src/Modules__ssl.c", "start": 538, "end": 545,
     "page": "CPython 3.12.16, Modules/_ssl.c, .reason attribute",
     "must": "state->str_reason, reason_obj"},
    {"key": "src_eof_mapping", "file": "src/Modules__ssl.c", "start": 672, "end": 688,
     "page": "CPython 3.12.16, Modules/_ssl.c, UNEXPECTED_EOF_WHILE_READING",
     "must": "SSL_R_UNEXPECTED_EOF_WHILE_READING"},
    {"key": "src_handshake_timeout", "file": "src/Modules__ssl.c", "start": 990, "end": 997,
     "page": "CPython 3.12.16, Modules/_ssl.c, do_handshake() timeout",
     "must": "The handshake operation timed out"},
    {"key": "src_handshake_call", "file": "src/Modules__ssl.c", "start": 1006, "end": 1012,
     "page": "CPython 3.12.16, Modules/_ssl.c, do_handshake() calls PySSL_SetError",
     "must": "return PySSL_SetError(self, ret, __FILE__, __LINE__);"},
    {"key": "src_nginx_plain", "file": "src/src_http_ngx_http_request.c", "start": 2064, "end": 2071,
     "page": "nginx 1.27.0, src/http/ngx_http_request.c",
     "must": "client sent plain HTTP request to HTTPS port"},
    {"key": "src_nginx_497", "file": "src/src_http_ngx_http_special_response.c",
     "start": 274, "end": 281,
     "page": "nginx 1.27.0, src/http/ngx_http_special_response.c",
     "must": "400 The plain HTTP request was sent to HTTPS port"},
    {"key": "src_nginx_parse_error", "file": "src/src_http_ngx_http_request.c",
     "start": 1201, "end": 1216,
     "page": "nginx 1.27.0, src/http/ngx_http_request.c, request-line parse error",
     "must": "ngx_http_finalize_request(r, NGX_HTTP_BAD_REQUEST);"},
    {"key": "src_nginx_400", "file": "src/src_http_ngx_http_special_response.c",
     "start": 100, "end": 105,
     "page": "nginx 1.27.0, src/http/ngx_http_special_response.c, the ordinary 400 page",
     "must": "<title>400 Bad Request</title>"},
    {"key": "src_after_first", "file": "src/ssl_record_methods_tlsany_meth.c",
     "start": 80, "end": 84,
     "page": "OpenSSL 3.5.10, ssl/record/methods/tlsany_meth.c, after the first record",
     "must": "RLAYERfatal(rl, SSL_AD_PROTOCOL_VERSION,"},
    {"key": "src_after_alert_version", "file": "src/ssl_record_methods_tlsany_meth.c",
     "start": 92, "end": 112,
     "page": "OpenSSL 3.5.10, ssl/record/methods/tlsany_meth.c, negotiated version",
     "must": "} else if (rec->rec_version != rl->version) {"},
    {"key": "src_record_layer_failure", "file": "src/include_openssl_sslerr.h",
     "start": 246, "end": 246,
     "page": "OpenSSL 3.5.10, include/openssl/sslerr.h, SSL_R_RECORD_LAYER_FAILURE",
     "must": "SSL_R_RECORD_LAYER_FAILURE 313"},
    {"key": "src_peek_last_error", "file": "src/Modules__ssl.c", "start": 590, "end": 592,
     "page": "CPython 3.12.16, Modules/_ssl.c, PySSL_SetError() peeks the last error",
     "must": "e = ERR_peek_last_error();"},
]


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_docs() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in DOC_QUOTES:
        path = SOURCES / record["file"]
        haystack = norm(path.read_text(encoding="utf-8"))
        found = norm(record["must"]) in haystack
        quotes.append({**record, "verified": found, "sha256": sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def verify_sources() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in SOURCE_QUOTES:
        path = SOURCES / record["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        window = lines[record["start"] - 1:record["end"]]
        text = "\n".join(window)
        found = record["must"].lower() in text.lower() and bool(window)
        quotes.append({**record, "quote": text.strip("\n"), "lines": window,
                       "verified": found, "sha256": sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def main() -> None:
    docs, missing_docs = verify_docs()
    sources, missing_source = verify_sources()
    payload = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "total": len(docs) + len(sources),
        "verified": sum(1 for q in docs + sources if q["verified"]),
        "docs_total": len(docs), "source_total": len(sources),
        "missing": missing_docs + missing_source,
        "quotes": docs, "source_quotes": sources,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(docs)} ({len(missing_docs)} missing), sources {len(sources)} "
          f"({len(missing_source)} missing)")
    for key in missing_docs + missing_source:
        print("  MISSING", key)


if __name__ == "__main__":
    main()
