"""Fetch the documentation pages the article quotes, save text + sha256, and copy stdlib sources."""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
CLIENTS = SOURCES / "clients" / "cpython-3.12.16"

PAGES = [
    ("python-cmdline", "https://docs.python.org/3/using/cmdline.html"),
    ("python-tutorial-modules", "https://docs.python.org/3/tutorial/modules.html"),
    ("python-sys", "https://docs.python.org/3/library/sys.html"),
    ("python-site", "https://docs.python.org/3/library/site.html"),
    ("python-pycompile", "https://docs.python.org/3/library/py_compile.html"),
    ("python-import", "https://docs.python.org/3/reference/import.html"),
    ("python-runpy", "https://docs.python.org/3/library/runpy.html"),
    ("python-venv", "https://docs.python.org/3/library/venv.html"),
    ("pep552", "https://peps.python.org/pep-0552/"),
]

CLIENT_FILES = [
    ("site.py", "/usr/local/lib/python3.12/site.py"),
    ("runpy.py", "/usr/local/lib/python3.12/runpy.py"),
    ("py_compile.py", "/usr/local/lib/python3.12/py_compile.py"),
    ("importlib_bootstrap_external.py",
     "/usr/local/lib/python3.12/importlib/_bootstrap_external.py"),
    ("importlib_bootstrap.py", "/usr/local/lib/python3.12/importlib/_bootstrap.py"),
]


def html_to_text(source: str) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(source, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer"]):
        tag.decompose()
    main = soup.find("div", {"role": "main"}) or soup.find("main") or soup
    text = main.get_text("\n")
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(lines).strip() + "\n"


def main() -> None:
    SOURCES.mkdir(parents=True, exist_ok=True)
    CLIENTS.mkdir(parents=True, exist_ok=True)
    record = []
    for name, url in PAGES:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        body = urllib.request.urlopen(request, timeout=90).read()
        html_path = SOURCES / f"{name}.html"
        html_path.write_bytes(body)
        text = html_to_text(body.decode("utf-8", "replace"))
        txt_path = SOURCES / f"{name}.txt"
        txt_path.write_text(text, encoding="utf-8")
        record.append({
            "name": name, "url": url,
            "html_sha256": hashlib.sha256(body).hexdigest(),
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "lines": len(text.splitlines()),
        })
        print(f"{name:24} {len(text.splitlines()):5} lines  {url}")
    (SOURCES / "downloads.json").write_text(
        json.dumps({"files": record}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    manifest = {"python": "3.12.16", "files": []}
    for local, original in CLIENT_FILES:
        data = pathlib.Path(original).read_bytes()
        target = CLIENTS / local
        target.write_bytes(data)
        lines = data.decode("utf-8").splitlines()
        manifest["files"].append({
            "relative": f"cpython-3.12.16/{local}", "original": original,
            "lines": len(lines), "sha256": hashlib.sha256(data).hexdigest()})
        print(f"{local:34} {len(lines):5} lines")
    (SOURCES / "clients" / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
