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
    ("src/events.py", "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/asyncio/events.py"),
    ("src/runners.py", "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/asyncio/runners.py"),
    ("src/base_events.py", "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/asyncio/base_events.py"),
    ("docs/asyncio-eventloop.html", "https://docs.python.org/3.12/library/asyncio-eventloop.html"),
    ("docs/asyncio-runner.html", "https://docs.python.org/3.12/library/asyncio-runner.html"),
    ("docs/asyncio-policy.html", "https://docs.python.org/3.12/library/asyncio-policy.html"),
    ("src314/events.py", "https://raw.githubusercontent.com/python/cpython/v3.14.10/Lib/asyncio/events.py"),
    ("src314/runners.py", "https://raw.githubusercontent.com/python/cpython/v3.14.10/Lib/asyncio/runners.py"),
    ("src314/base_events.py", "https://raw.githubusercontent.com/python/cpython/v3.14.10/Lib/asyncio/base_events.py"),
    ("docs314/asyncio-eventloop.html", "https://docs.python.org/3.14/library/asyncio-eventloop.html"),
    ("docs314/asyncio-runner.html", "https://docs.python.org/3.14/library/asyncio-runner.html"),
    ("docs314/asyncio-policy.html", "https://docs.python.org/3.14/library/asyncio-policy.html"),
    ("docs314/whatsnew-3.14.html", "https://docs.python.org/3.14/whatsnew/3.14.html"),
]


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
        series = quote.get("series", "3.12")
        if quote["kind"] == "doc":
            page = quote["page"]
            folder = "docs" if series == "3.12" else "docs" + series.replace(".", "")
            found = normalize(quote["quote"]) in page_text(live[f"{folder}/" + page])
        else:
            folder = "src" if series == "3.12" else "src" + series.replace(".", "")
            lines = live[f"{folder}/" + quote["file"].split("/")[-1]].decode("utf-8").splitlines()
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
            print("  differs:", rel)
    if record["files_identical"] != record["files_total"] or verified != len(quotes):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
