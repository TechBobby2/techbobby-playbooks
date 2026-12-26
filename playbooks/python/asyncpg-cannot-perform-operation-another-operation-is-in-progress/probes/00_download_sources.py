"""Fetch the documentation pages and copy the library sources the quotations come from.

    python3 probes/00_download_sources.py    # writes sources/ and sources/downloads.json
"""
from __future__ import annotations

import hashlib
import html
import importlib.metadata as md
import importlib.util
import json
import pathlib
import re
import shutil
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
SRC = SOURCES / "src"
UA = {"User-Agent": "Mozilla/5.0 (compatible; techbobby-research)"}

DOCS = [
    ("asyncpg_usage", "https://magicstack.github.io/asyncpg/current/usage.html"),
    ("asyncpg_api", "https://magicstack.github.io/asyncpg/current/api/index.html"),
    ("pg16_protocol_flow", "https://www.postgresql.org/docs/16/protocol-flow.html"),
    ("asyncio_task", "https://docs.python.org/3/library/asyncio-task.html"),
]

PACKAGE_FILES = [
    ("asyncpg", "connection.py"),
    ("asyncpg", "pool.py"),
    ("asyncpg", "connresource.py"),
    ("asyncpg", "cursor.py"),
    ("asyncpg", "transaction.py"),
    ("asyncpg", "protocol/protocol.pyx"),
    ("asyncpg", "exceptions/_base.py"),
    ("asyncpg", "exceptions/__init__.py"),
]


def html_text(source: str) -> str:
    source = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", source, flags=re.S | re.I)
    source = re.sub(r"</?(?:p|div|li|tr|td|th|h1|h2|h3|h4|h5|code|pre|br|dt|dd|section|article)"
                    r"[^>]*>", "\n", source, flags=re.I)
    source = re.sub(r"<[^>]+>", " ", source)
    text = html.unescape(source)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def fetch(name: str, url: str) -> dict:
    request = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(request, timeout=90) as response:
        status = response.status
        body = response.read()
    raw = SOURCES / f"{name}.html"
    raw.write_bytes(body)
    text_file = SOURCES / f"{name}.txt"
    text_file.write_text(html_text(body.decode("utf-8", "replace")), encoding="utf-8")
    return {"name": name, "url": url, "status": status, "bytes": len(body),
            "file": raw.name, "sha256": hashlib.sha256(body).hexdigest(),
            "text_file": text_file.name,
            "text_sha256": hashlib.sha256(text_file.read_bytes()).hexdigest(),
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}


def copy_package_file(distribution: str, relative: str) -> dict:
    spec = importlib.util.find_spec(distribution)
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit(f"{distribution} is not installed")
    package_dir = pathlib.Path(next(iter(spec.submodule_search_locations)))
    source = package_dir / relative
    target = SRC / f"{distribution}_{relative.replace('/', '_')}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return {"kind": "installed-source", "package": distribution,
            "version": md.version(distribution), "relative": relative,
            "file": str(target.relative_to(SOURCES)),
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "bytes": target.stat().st_size}


def main() -> None:
    SOURCES.mkdir(exist_ok=True)
    SRC.mkdir(exist_ok=True)
    records = {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "docs": [], "sources": []}
    for name, url in DOCS:
        row = fetch(name, url)
        records["docs"].append(row)
        print(f"{row['status']} {row['bytes']:>9} bytes {name} {url}")
    for distribution, relative in PACKAGE_FILES:
        row = copy_package_file(distribution, relative)
        records["sources"].append(row)
        print(f"copied {distribution} {row['version']} {relative} -> {row['file']}")
    (SOURCES / "downloads.json").write_text(json.dumps(records, indent=1) + "\n",
                                             encoding="utf-8")
    print(f"docs {len(records['docs'])}, sources {len(records['sources'])}")


if __name__ == "__main__":
    main()
