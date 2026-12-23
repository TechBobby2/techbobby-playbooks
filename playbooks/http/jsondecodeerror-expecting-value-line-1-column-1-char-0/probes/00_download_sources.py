"""Fetch the pages the article quotes, save text + sha256, and copy the installed sources."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import re
import sysconfig
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
CLIENTS = SOURCES / "clients"
STDLIB = pathlib.Path(sysconfig.get_paths()["stdlib"])

PAGES = [
    ("json-docs", "https://docs.python.org/3.12/library/json.html"),
    ("httpx-api", "https://www.python-httpx.org/api/"),
    ("requests-api", "https://requests.readthedocs.io/en/latest/api/"),
]

PLAIN = [
    ("rfc8259.txt", "https://www.rfc-editor.org/rfc/rfc8259.txt"),
]


def installed(relative: str) -> str:
    top = relative.split("/", 1)[0]
    spec = importlib.util.find_spec(top)
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit(f"{top} is not installed; install requirements.txt first")
    return str(pathlib.Path(next(iter(spec.submodule_search_locations))) / relative)


CLIENT_FILES = [
    ("json_decoder.py", str(STDLIB / "json" / "decoder.py")),
    ("json_init.py", str(STDLIB / "json" / "__init__.py")),
    ("httpx_models.py", installed("httpx/_models.py")),
    ("requests_models.py", installed("requests/models.py")),
    ("requests_exceptions.py", installed("requests/exceptions.py")),
    ("fastapi_routing.py", installed("fastapi/routing.py")),
    ("starlette_requests.py", installed("starlette/requests.py")),
    ("flask_wrappers.py", installed("flask/wrappers.py")),
]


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
    CLIENTS.mkdir(parents=True, exist_ok=True)
    record = []
    for name, url in PAGES:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        body = urllib.request.urlopen(request, timeout=90).read()
        (SOURCES / f"{name}.html").write_bytes(body)
        text = html_to_text(body.decode("utf-8", "replace"))
        (SOURCES / f"{name}.txt").write_text(text, encoding="utf-8")
        record.append({"name": name, "url": url, "kind": "html",
                       "html_sha256": hashlib.sha256(body).hexdigest(),
                       "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                       "lines": len(text.splitlines())})
        print(f"{name:20} {len(text.splitlines()):5} lines  {url}")
    for name, url in PLAIN:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        body = urllib.request.urlopen(request, timeout=90).read()
        text = body.decode("utf-8", "replace")
        (SOURCES / name).write_text(text, encoding="utf-8")
        record.append({"name": name, "url": url, "kind": "text",
                       "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                       "lines": len(text.splitlines())})
        print(f"{name:20} {len(text.splitlines()):5} lines  {url}")
    (SOURCES / "downloads.json").write_text(
        json.dumps({"files": record}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    manifest = {"files": []}
    for local, original in CLIENT_FILES:
        data = pathlib.Path(original).read_bytes()
        target = CLIENTS / local
        target.write_bytes(data)
        lines = data.decode("utf-8").splitlines()
        manifest["files"].append({
            "relative": local, "original": original, "lines": len(lines),
            "sha256": hashlib.sha256(data).hexdigest()})
        print(f"{local:28} {len(lines):5} lines")
    (CLIENTS / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
