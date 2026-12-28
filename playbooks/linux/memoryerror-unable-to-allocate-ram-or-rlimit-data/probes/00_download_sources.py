"""Fetch the documentation pages and the source files quoted in the article.

    python3 probes/00_download_sources.py    # writes sources/ and sources/downloads.json
"""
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
SRC = SOURCES / "src"
UA = {"User-Agent": "Mozilla/5.0 (compatible; techbobby-research)"}

DOCS = [
    ("py_resource", "https://docs.python.org/3.12/library/resource.html"),
    ("py_exceptions", "https://docs.python.org/3.12/library/exceptions.html"),
    ("py_mmap", "https://docs.python.org/3.12/library/mmap.html"),
    ("man_getrlimit", "https://man7.org/linux/man-pages/man2/getrlimit.2.html"),
]

CPYTHON_REF = "https://raw.githubusercontent.com/python/cpython/v3.12.16/"
NUMPY_REF = "https://raw.githubusercontent.com/numpy/numpy/v2.5.4/"
KERNEL_REF = "https://raw.githubusercontent.com/torvalds/linux/v6.12/"

SOURCES_LIST = [
    ("cpython", "CPython 3.12.16", "Python/errors.c", CPYTHON_REF),
    ("cpython", "CPython 3.12.16", "Objects/exceptions.c", CPYTHON_REF),
    ("numpy", "numpy 2.5.4", "numpy/_core/_exceptions.py", NUMPY_REF),
    ("numpy", "numpy 2.5.4", "numpy/_core/src/multiarray/ctors.c", NUMPY_REF),
    ("numpy", "numpy 2.5.4", "numpy/_core/src/multiarray/alloc.c", NUMPY_REF),
    ("linux", "Linux 6.12", "mm/mmap.c", KERNEL_REF),
    ("linux", "Linux 6.12", "mm/vma.h", KERNEL_REF),
    ("linux", "Linux 6.12", "mm/util.c", KERNEL_REF),
    ("linux", "Linux 6.12", "Documentation/mm/overcommit-accounting.rst", KERNEL_REF),
]


def html_text(source: str) -> str:
    source = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", source, flags=re.S | re.I)
    source = re.sub(r"</?(?:p|div|li|tr|td|th|h1|h2|h3|h4|h5|code|pre|br|dt|dd|section|article)"
                    r"[^>]*>", "\n", source, flags=re.I)
    source = re.sub(r"<[^>]+>", " ", source)
    text = html.unescape(source)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def fetch_doc(name: str, url: str) -> dict:
    request = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(request, timeout=120) as response:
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


def main() -> None:
    SOURCES.mkdir(exist_ok=True)
    SRC.mkdir(exist_ok=True)
    records = {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "docs": [], "sources": []}
    for name, url in DOCS:
        row = fetch_doc(name, url)
        records["docs"].append(row)
        print(f"{row['status']} {row['bytes']:>8} bytes {name}")
    for kind, release, relative, base in SOURCES_LIST:
        url = base + relative
        request = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(request, timeout=120) as response:
            body = response.read()
        target = SRC / relative.replace("/", "_")
        target.write_bytes(body)
        records["sources"].append({
            "kind": kind, "release": release, "relative": relative, "url": url,
            "file": str(target.relative_to(SOURCES)),
            "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)})
        print(f"src {len(body):>8} bytes {relative}")
    (SOURCES / "downloads.json").write_text(json.dumps(records, indent=1) + "\n",
                                             encoding="utf-8")
    print(f"docs {len(records['docs'])}, sources {len(records['sources'])}")


if __name__ == "__main__":
    main()
