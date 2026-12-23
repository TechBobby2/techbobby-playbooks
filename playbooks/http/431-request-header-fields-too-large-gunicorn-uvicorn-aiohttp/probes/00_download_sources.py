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
    ("gunicorn-settings", "https://gunicorn.org/reference/settings/"),
    ("uvicorn-settings", "https://uvicorn.dev/settings/"),
    ("aiohttp-web-reference", "https://docs.aiohttp.org/en/stable/web_reference.html"),
    ("h11-api", "https://h11.readthedocs.io/en/latest/api.html"),
]

PLAIN = [
    ("rfc9110", "https://www.rfc-editor.org/rfc/rfc9110.txt"),
    ("rfc6585", "https://www.rfc-editor.org/rfc/rfc6585.txt"),
]


def installed(relative: str) -> str:
    top = relative.split("/", 1)[0]
    spec = importlib.util.find_spec(top)
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit(f"{top} is not installed; install requirements.txt first")
    return str(pathlib.Path(next(iter(spec.submodule_search_locations))) / relative)


CLIENT_FILES = [
    ("gunicorn_config.py", installed("gunicorn/config.py")),
    ("gunicorn_message.py", installed("gunicorn/http/message.py")),
    ("gunicorn_worker_base.py", installed("gunicorn/workers/base.py")),
    ("h11_connection.py", installed("h11/_connection.py")),
    ("uvicorn_h11_impl.py", installed("uvicorn/protocols/http/h11_impl.py")),
    ("uvicorn_httptools_impl.py", installed("uvicorn/protocols/http/httptools_impl.py")),
    ("uvicorn_config.py", installed("uvicorn/config.py")),
    ("aiohttp_web_protocol.py", installed("aiohttp/web_protocol.py")),
    ("aiohttp_http_parser.py", installed("aiohttp/http_parser.py")),
    ("aiohttp_http_exceptions.py", installed("aiohttp/http_exceptions.py")),
    ("http_server.py", str(STDLIB / "http" / "server.py")),
    ("http_client.py", str(STDLIB / "http" / "client.py")),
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
        print(f"{name:24} {len(text.splitlines()):5} lines  {url}")
    for name, url in PLAIN:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        body = urllib.request.urlopen(request, timeout=90).read()
        text = body.decode("utf-8", "replace")
        (SOURCES / f"{name}.txt").write_text(text, encoding="utf-8")
        record.append({"name": name, "url": url, "kind": "text",
                       "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                       "lines": len(text.splitlines())})
        print(f"{name:24} {len(text.splitlines()):5} lines  {url}")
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
