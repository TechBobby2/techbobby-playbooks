#!/usr/bin/env python3
"""Check the saved sources and quotations against the live public copies."""
from __future__ import annotations

import hashlib
import html
import json
import pathlib
import re
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "11_upstream.json"

FILES = [
    ("src/_ssl.c", "https://raw.githubusercontent.com/python/cpython/v3.12.16/Modules/_ssl.c"),
    ("src/ssl.py", "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/ssl.py"),
    ("docs/ssl.html", "https://docs.python.org/3.12/library/ssl.html"),
    ("docs/socket.html", "https://docs.python.org/3.12/library/socket.html"),
    ("docs/ssl_get_error.html", "https://docs.openssl.org/3.5/man3/SSL_get_error/"),
]
MESSAGE_LINES = {"1011": "do_handshake", "2428": "send", "2581": "recv", "2707": "unwrap"}


def normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return text.strip()


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def page_text(raw: bytes) -> str:
    text = raw.decode("utf-8", "replace")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S)
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", text)))


def main() -> None:
    files = {}
    live = {}
    for rel, url in FILES:
        body = download(url)
        live[rel] = body
        saved = (SOURCES / rel).read_bytes()
        files[rel] = {
            "url": url,
            "bytes": len(body),
            "sha256_live": hashlib.sha256(body).hexdigest(),
            "sha256_saved": hashlib.sha256(saved).hexdigest(),
            "identical": body == saved,
        }
    quotes = json.loads((ROOT / "results" / "07_sources.json").read_text(encoding="utf-8"))["quotes"]
    verified = 0
    for quote in quotes:
        if quote["kind"] == "doc":
            page = quote["page"]
            found = normalize(quote["quote"]) in page_text(live["docs/" + page])
        else:
            lines = live["src/" + quote["file"].split("/")[-1]].decode("utf-8").splitlines()
            chunk = lines[quote["start"] - 1:quote["end"]]
            found = ("\n".join(chunk) == "\n".join(quote["lines"]))
        quote["verified_live"] = found
        verified += 1 if found else 0
    c_lines = live["src/_ssl.c"].decode("utf-8").splitlines()
    message_lines = {}
    for number, name in MESSAGE_LINES.items():
        line = c_lines[int(number) - 1]
        message_lines[name] = {"line": int(number), "text": line.strip(),
                               "is_set_error_call": "PySSL_SetError" in line}
    record = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "files": files,
        "files_identical": sum(1 for row in files.values() if row["identical"]),
        "files_total": len(files),
        "quotes_total": len(quotes),
        "quotes_verified_live": verified,
        "message_lines": message_lines,
        "message_lines_ok": all(row["is_set_error_call"] for row in message_lines.values()),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"upstream: {record['files_identical']} of {record['files_total']} saved files identical "
          f"to the live copies; {verified} of {len(quotes)} quotes verified live; "
          f"message lines ok: {record['message_lines_ok']}")
    if record["files_identical"] != record["files_total"] or verified != len(quotes) \
            or not record["message_lines_ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
