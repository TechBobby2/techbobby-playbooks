"""Fetch the documentation pages and CPython source files the article quotes, with sha256.

    python3 probes/00_download_sources.py
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"

PAGES = [
    ("pycf", "https://docs.python.org/3.12/library/concurrent.futures.html"),
    ("pyasyncio_loop", "https://docs.python.org/3.12/library/asyncio-eventloop.html"),
    ("pyasyncio_task", "https://docs.python.org/3.12/library/asyncio-task.html"),
    ("pyasyncio_runner", "https://docs.python.org/3.12/library/asyncio-runner.html"),
    ("pythreading", "https://docs.python.org/3.12/library/threading.html"),
    ("pyatexit", "https://docs.python.org/3.12/library/atexit.html"),
    ("pysys", "https://docs.python.org/3.12/library/sys.html"),
]

SOURCE_URLS = {
    "concurrent_futures_thread.py":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/concurrent/futures/thread.py",
    "concurrent_futures_process.py":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/concurrent/futures/process.py",
    "concurrent_futures_base.py":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/concurrent/futures/_base.py",
    "asyncio_base_events.py":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/asyncio/base_events.py",
    "asyncio_runners.py":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/asyncio/runners.py",
    "asyncio_threads.py":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/asyncio/threads.py",
    "threading.py":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Lib/threading.py",
    "atexitmodule.c":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Modules/atexitmodule.c",
    "sysmodule.c":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Python/sysmodule.c",
    "pylifecycle.c":
        "https://raw.githubusercontent.com/python/cpython/v3.12.16/Python/pylifecycle.c",
}


def html_to_text(source: str) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(source, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer"]):
        tag.decompose()
    main = soup.find("main") or soup.find("div", {"role": "main"}) or soup
    text = main.get_text("\n")
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(lines).strip() + "\n"


def main() -> None:
    SOURCES.mkdir(parents=True, exist_ok=True)
    src = SOURCES / "src"
    src.mkdir(exist_ok=True)
    record = {"pages": [], "source_files": []}
    for name, url in PAGES:
        path = SOURCES / f"{name}.html"
        if not path.exists():
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            path.write_bytes(urllib.request.urlopen(request, timeout=90).read())
        body = path.read_bytes()
        text = html_to_text(body.decode("utf-8", "replace"))
        (SOURCES / f"{name}.txt").write_text(text, encoding="utf-8")
        record["pages"].append({
            "name": name, "url": url, "html_sha256": hashlib.sha256(body).hexdigest(),
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "lines": len(text.splitlines())})
        print(f"{name:16} {len(text.splitlines()):5} lines  {url}")
    for name, url in SOURCE_URLS.items():
        path = src / name
        if not path.exists():
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            path.write_bytes(urllib.request.urlopen(request, timeout=90).read())
        record["source_files"].append({
            "name": f"src/{name}", "url": url,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "lines": len(path.read_text(encoding="utf-8", errors="replace").splitlines())})
        print(f"src/{name:32} {record['source_files'][-1]['lines']:5} lines")
    (SOURCES / "downloads.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
