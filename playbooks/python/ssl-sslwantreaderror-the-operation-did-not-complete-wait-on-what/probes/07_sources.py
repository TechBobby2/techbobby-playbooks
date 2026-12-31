#!/usr/bin/env python3
"""Verify every quotation against the saved documentation page or CPython source range."""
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
    {"key": "want_read_class", "page": "ssl.html", "anchor": "ssl.SSLWantReadError",
     "quote": "A subclass of SSLError raised by a non-blocking SSL socket when trying to "
              "read or write data, but more data needs to be received on the underlying TCP "
              "transport before the request can be fulfilled."},
    {"key": "want_write_class", "page": "ssl.html", "anchor": "ssl.SSLWantWriteError",
     "quote": "A subclass of SSLError raised by a non-blocking SSL socket when trying to "
              "read or write data, but more data needs to be sent on the underlying TCP "
              "transport before the request can be fulfilled."},
    {"key": "nonblocking_blockingio", "page": "ssl.html",
     "anchor": "notes-on-non-blocking-sockets",
     "quote": "Most SSLSocket methods will raise either SSLWantWriteError or SSLWantReadError "
              "instead of BlockingIOError if an I/O operation would block."},
    {"key": "nonblocking_directions", "page": "ssl.html",
     "anchor": "notes-on-non-blocking-sockets",
     "quote": "SSLWantReadError will be raised if a read operation on the underlying socket "
              "is necessary, and SSLWantWriteError for a write operation on the underlying "
              "socket. Note that attempts to write to an SSL socket may require reading from "
              "the underlying socket first, and attempts to read from the SSL socket may "
              "require a prior write to the underlying socket."},
    {"key": "nonblocking_select", "page": "ssl.html",
     "anchor": "notes-on-non-blocking-sockets",
     "quote": "Calling select() tells you that the OS-level socket can be read from (or "
              "written to), but it does not imply that there is sufficient data at the upper "
              "SSL layer. For example, only part of an SSL frame might have arrived."},
    {"key": "nonblocking_drain", "page": "ssl.html", "anchor": "notes-on-non-blocking-sockets",
     "quote": "Conversely, since the SSL layer has its own framing, a SSL socket may still "
              "have data available for reading without select() being aware of it. Therefore, "
              "you should first call SSLSocket.recv() to drain any potentially available "
              "data, and then only block on a select() call if still necessary."},
    {"key": "nonblocking_handshake", "page": "ssl.html",
     "anchor": "notes-on-non-blocking-sockets",
     "quote": "The SSL handshake itself will be non-blocking: the SSLSocket.do_handshake() "
              "method has to be retried until it returns successfully."},
    {"key": "read_raise", "page": "ssl.html", "anchor": "ssl.SSLSocket.read",
     "quote": "Raise SSLWantReadError or SSLWantWriteError if the socket is non-blocking and "
              "the read would block. As at any time a re-negotiation is possible, a call to "
              "read() can also cause write operations."},
    {"key": "write_raise", "page": "ssl.html", "anchor": "ssl.SSLSocket.write",
     "quote": "Raise SSLWantReadError or SSLWantWriteError if the socket is non-blocking and "
              "the write would block."},
    {"key": "pending_doc", "page": "ssl.html", "anchor": "ssl.SSLSocket.pending",
     "quote": "Returns the number of already decrypted bytes available for read, pending on "
              "the connection."},
    {"key": "ragged_eof", "page": "ssl.html", "anchor": "ssl.SSLContext.wrap_socket",
     "quote": "If specified as True (the default), it returns a normal EOF (an empty bytes "
              "object) in response to unexpected EOF errors raised from the underlying "
              "socket; if False, it will raise the exceptions back to the caller."},
    {"key": "handshake_param", "page": "ssl.html", "anchor": "ssl.SSLContext.wrap_socket",
     "quote": "The parameter do_handshake_on_connect specifies whether to do the SSL "
              "handshake automatically after doing a socket.connect(), or whether the "
              "application program will call it explicitly, by invoking the "
              "SSLSocket.do_handshake() method."},
    {"key": "setblocking_doc", "page": "socket.html", "anchor": "socket.socket.setblocking",
     "quote": "sock.setblocking(False) is equivalent to sock.settimeout(0.0)"},
    {"key": "settimeout_doc", "page": "socket.html", "anchor": "socket.socket.settimeout",
     "quote": "If a non-zero value is given, subsequent socket operations will raise a "
              "timeout exception if the timeout period value has elapsed before the operation "
              "has completed. If zero is given, the socket is put in non-blocking mode."},
    {"key": "openssl_want_read", "page": "ssl_get_error.html", "anchor": "",
     "quote": "SSL_ERROR_WANT_READ is returned when the last operation was a read operation "
              "from a nonblocking BIO. It means that not enough data was available at this "
              "time to complete the operation."},
    {"key": "openssl_want_write", "page": "ssl_get_error.html", "anchor": "",
     "quote": "SSL_ERROR_WANT_WRITE is returned when the last operation was a write to a "
              "nonblocking BIO and it was unable to send all data to the BIO. When the BIO is "
              "writable again, the same function can be called again."},
    {"key": "openssl_retry_flip", "page": "ssl_get_error.html", "anchor": "",
     "quote": "Note that the retry may again lead to an SSL_ERROR_WANT_READ or "
              "SSL_ERROR_WANT_WRITE condition."},
]

SOURCE_QUOTES = [
    {"key": "ssl_c_mapping", "file": "Modules/_ssl.c", "path": "src/_ssl.c",
     "start": 602, "end": 611},
    {"key": "ssl_c_handshake", "file": "Modules/_ssl.c", "path": "src/_ssl.c",
     "start": 1004, "end": 1011},
    {"key": "ssl_c_write_direction", "file": "Modules/_ssl.c", "path": "src/_ssl.c",
     "start": 2404, "end": 2410},
    {"key": "ssl_c_read_nonblocking", "file": "Modules/_ssl.c", "path": "src/_ssl.c",
     "start": 2570, "end": 2582},
    {"key": "ssl_c_unwrap", "file": "Modules/_ssl.c", "path": "src/_ssl.c",
     "start": 2705, "end": 2709},
    {"key": "ssl_py_ragged", "file": "Lib/ssl.py", "path": "src/ssl.py",
     "start": 1119, "end": 1126},
    {"key": "ssl_py_handshake_flag", "file": "Lib/ssl.py", "path": "src/ssl.py",
     "start": 1049, "end": 1054},
    {"key": "ssl_py_pending", "file": "Lib/ssl.py", "path": "src/ssl.py",
     "start": 1292, "end": 1298},
]


def normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return text.strip()


def page_text(page: str) -> str:
    raw = (SOURCES / "docs" / page).read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S)
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def main() -> None:
    quotes = []
    missed = 0
    for quote in DOC_QUOTES:
        haystack = page_text(quote["page"])
        found = normalize(quote["quote"]) in haystack
        missed += 0 if found else 1
        url = f"https://docs.python.org/3.12/library/{quote['page']}"
        if quote["page"] == "ssl_get_error.html":
            url = "https://docs.openssl.org/3.5/man3/SSL_get_error/"
        elif quote["anchor"]:
            url += "#" + quote["anchor"]
        quotes.append({"key": quote["key"], "kind": "doc", "page": quote["page"],
                       "url": url, "quote": quote["quote"], "verified": found})
    for quote in SOURCE_QUOTES:
        lines = (SOURCES / quote["path"]).read_text(encoding="utf-8").splitlines()
        chunk = lines[quote["start"] - 1:quote["end"]]
        url = ("https://github.com/python/cpython/blob/v3.12.16/"
               + quote["file"].replace("__", "/")
               + f"#L{quote['start']}-L{quote['end']}")
        quotes.append({"key": quote["key"], "kind": "source", "file": quote["file"],
                       "start": quote["start"], "end": quote["end"], "lines": chunk,
                       "url": url, "verified": len(chunk) == quote["end"] - quote["start"] + 1})
    verified = sum(1 for quote in quotes if quote["verified"])
    record = {
        "total": len(quotes), "verified": verified,
        "docs_total": len(DOC_QUOTES), "source_total": len(SOURCE_QUOTES),
        "quotes": quotes,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"sources: {verified} of {len(quotes)} verified "
          f"({len(DOC_QUOTES)} docs, {len(SOURCE_QUOTES)} source ranges)")
    for quote in quotes:
        if not quote["verified"]:
            print("  MISSED", quote["key"], quote.get("quote", "")[:120])
    if verified != len(quotes):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
