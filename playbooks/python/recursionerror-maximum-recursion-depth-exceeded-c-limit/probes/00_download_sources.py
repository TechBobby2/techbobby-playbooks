"""Fetch the pages the article quotes and record their text and sha256.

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
    ("pysys", "https://docs.python.org/3.12/library/sys.html"),
    ("pyexceptions", "https://docs.python.org/3.12/library/exceptions.html"),
    ("pythreading", "https://docs.python.org/3.12/library/threading.html"),
    ("pyfaulthandler", "https://docs.python.org/3.12/library/faulthandler.html"),
    ("pyresource", "https://docs.python.org/3.12/library/resource.html"),
    ("whatsnew312", "https://docs.python.org/3.12/whatsnew/3.12.html"),
    ("whatsnew311", "https://docs.python.org/3.12/whatsnew/3.11.html"),
    ("pyjson", "https://docs.python.org/3.12/library/json.html"),
    ("pytraceback", "https://docs.python.org/3.12/library/traceback.html"),
    ("whatsnew314", "https://docs.python.org/3.14/whatsnew/3.14.html"),
]

SOURCE_FILES = [
    "Include_cpython_pystate.h", "Include_internal_pycore_ceval.h", "Python_ceval.c",
    "Python_pystate.c", "Python_sysmodule.c", "Objects_object.c", "Modules__json.c",
    "Modules__pickle.c", "Modules_faulthandler.c", "Python_traceback.c",
    "Python_ceval_314.c", "InternalDocs_stack_protection.md", "Include_cpython_pystate_313.h",
]

PAGE_URLS = {
    "Include_cpython_pystate.h": "https://raw.githubusercontent.com/python/cpython/"
                                "v3.12.16/Include/cpython/pystate.h",
    "Include_internal_pycore_ceval.h": "https://raw.githubusercontent.com/python/cpython/"
                                       "v3.12.16/Include/internal/pycore_ceval.h",
    "Python_ceval.c": "https://raw.githubusercontent.com/python/cpython/v3.12.16/Python/ceval.c",
    "Python_pystate.c": "https://raw.githubusercontent.com/python/cpython/v3.12.16/Python/pystate.c",
    "Python_sysmodule.c": "https://raw.githubusercontent.com/python/cpython/v3.12.16/Python/sysmodule.c",
    "Objects_object.c": "https://raw.githubusercontent.com/python/cpython/v3.12.16/Objects/object.c",
    "Modules__json.c": "https://raw.githubusercontent.com/python/cpython/v3.12.16/Modules/_json.c",
    "Modules__pickle.c": "https://raw.githubusercontent.com/python/cpython/v3.12.16/Modules/_pickle.c",
    "Modules_faulthandler.c": "https://raw.githubusercontent.com/python/cpython/"
                              "v3.12.16/Modules/faulthandler.c",
    "Python_traceback.c": "https://raw.githubusercontent.com/python/cpython/"
                          "v3.12.16/Python/traceback.c",
    "Python_ceval_314.c": "https://raw.githubusercontent.com/python/cpython/v3.14.0/Python/ceval.c",
    "InternalDocs_stack_protection.md": "https://raw.githubusercontent.com/python/cpython/3.14/"
                                         "InternalDocs/stack_protection.md",
    "Include_cpython_pystate_313.h": "https://raw.githubusercontent.com/python/cpython/"
                                      "v3.13.7/Include/cpython/pystate.h",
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
    for name in SOURCE_FILES:
        path = src / name
        if not path.exists():
            request = urllib.request.Request(PAGE_URLS[name], headers={"User-Agent": "Mozilla/5.0"})
            path.write_bytes(urllib.request.urlopen(request, timeout=90).read())
        record["source_files"].append({
            "name": f"src/{name}", "url": PAGE_URLS[name],
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "lines": len(path.read_text(encoding="utf-8", errors="replace").splitlines())})
        print(f"src/{name:32} {record['source_files'][-1]['lines']:5} lines")
    (SOURCES / "downloads.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
