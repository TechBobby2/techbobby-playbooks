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
    ("src/request.py", "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/urllib/request.py"),
    ("src/client.py", "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/http/client.py"),
    ("docs/rfc9110.txt", "https://www.rfc-editor.org/rfc/rfc9110.txt"),
    ("docs/rfc9112.txt", "https://www.rfc-editor.org/rfc/rfc9112.txt"),
    ("docs/urllib.request.html", "https://docs.python.org/3.12/library/urllib.request.html"),
    ("docs/httpx-env.html", "https://www.python-httpx.org/environment_variables/"),
    ("docs/requests-advanced.html", "https://requests.readthedocs.io/en/latest/user/advanced/"),
    ("docs/curl-manpage.html", "https://curl.se/docs/manpage.html"),
    ("docs/aiohttp-client-advanced.html",
     "https://docs.aiohttp.org/en/stable/client_advanced.html"),
]


def normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return text.strip()


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def page_text(raw: bytes, name: str) -> str:
    text = raw.decode("utf-8", "replace")
    if name.endswith(".txt"):
        return normalize(text)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S)
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", text)))


def main() -> None:
    files = {}
    live: dict[str, bytes] = {}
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
            found = normalize(quote["quote"]) in page_text(live["docs/" + page], page)
        else:
            name = quote["file"].split("/")[-1]
            lines = live["src/" + name].decode("utf-8").splitlines()
            chunk = lines[quote["start"] - 1:quote["end"]]
            found = "\n".join(chunk) == "\n".join(quote["lines"])
        quote["verified_live"] = found
        verified += 1 if found else 0
    record = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "files": files,
        "files_identical": sum(1 for row in files.values() if row["identical"]),
        "files_total": len(files),
        "quotes_total": len(quotes),
        "quotes_verified_live": verified,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"upstream: {record['files_identical']} of {record['files_total']} saved files identical "
          f"to the live copies; {verified} of {len(quotes)} quotes verified live")
    for rel, row in files.items():
        if not row["identical"]:
            print("  differs:", rel, row["bytes"])
    if record["files_identical"] != record["files_total"] or verified != len(quotes):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
