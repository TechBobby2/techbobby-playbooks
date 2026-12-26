"""Fetch the documentation pages and copy the library sources the quotations come from.

    python3 probes/00_download_sources.py    # writes sources/ and sources/downloads.json
"""
from __future__ import annotations

import hashlib
import html
import importlib.metadata as md
import json
import pathlib
import re
import shutil
import tarfile
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
SRC = SOURCES / "src"
SCRATCH = ROOT / "scratch"
UA = {"User-Agent": "Mozilla/5.0 (compatible; techbobby-research)"}

DOCS = [
    ("nginx_core", "https://nginx.org/en/docs/http/ngx_http_core_module.html"),
    ("rfc9110", "https://www.rfc-editor.org/rfc/rfc9110.txt"),
    ("aiohttp_web_reference", "https://docs.aiohttp.org/en/stable/web_reference.html"),
    ("cloudflare_413",
     "https://developers.cloudflare.com/support/troubleshooting/http-status-codes/"
     "4xx-client-error/error-413/"),
]

NGINX_TARBALL = "https://nginx.org/download/nginx-1.26.3.tar.gz"
NGINX_FILES = [
    "src/http/ngx_http_core_module.c",
    "src/http/ngx_http_request_body.c",
    "src/http/ngx_http_special_response.c",
]
CURL_TAG = "curl-8_14_1"
CURL_FILES = ["lib/http.c", "lib/http.h"]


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
    suffix = ".txt" if url.endswith(".txt") else ".html"
    raw = SOURCES / f"{name}{suffix}"
    raw.write_bytes(body)
    record = {"name": name, "url": url, "status": status, "bytes": len(body),
              "file": raw.name, "sha256": hashlib.sha256(body).hexdigest(),
              "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if suffix == ".html":
        text_file = SOURCES / f"{name}.txt"
        text_file.write_text(html_text(body.decode("utf-8", "replace")), encoding="utf-8")
        record["text_file"] = text_file.name
        record["text_sha256"] = hashlib.sha256(text_file.read_bytes()).hexdigest()
    return record


def copy_package_file(distribution: str, relative: str) -> dict:
    import importlib.util
    spec = importlib.util.find_spec(distribution)
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit(f"{distribution} is not installed")
    package_dir = pathlib.Path(next(iter(spec.submodule_search_locations)))
    source = package_dir / relative
    target = SRC / f"{distribution}_{relative.replace('/', '_')}"
    shutil.copyfile(source, target)
    return {"kind": "installed-source", "package": distribution,
            "version": md.version(distribution), "relative": relative,
            "file": str(target.relative_to(SOURCES)),
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "bytes": target.stat().st_size}


def fetch_curl_sources() -> list[dict]:
    rows = []
    for member in CURL_FILES:
        url = f"https://raw.githubusercontent.com/curl/curl/{CURL_TAG}/{member}"
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA),
                                    timeout=120) as response:
            data = response.read()
        target = SRC / ("curl_" + member.rsplit("/", 1)[-1])
        target.write_bytes(data)
        rows.append({"kind": "github-source", "url": url, "tag": CURL_TAG, "member": member,
                     "file": str(target.relative_to(SOURCES)),
                     "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    return rows


def copy_nginx_sources() -> list[dict]:
    SCRATCH.mkdir(exist_ok=True)
    tarball = SCRATCH / "nginx-1.26.3.tar.gz"
    if not tarball.exists():
        with urllib.request.urlopen(urllib.request.Request(NGINX_TARBALL, headers=UA),
                                    timeout=120) as response:
            tarball.write_bytes(response.read())
    rows = []
    with tarfile.open(tarball) as archive:
        for member in NGINX_FILES:
            full = "nginx-1.26.3/" + member
            handle = archive.extractfile(full)
            if handle is None:
                raise SystemExit(f"missing {full}")
            data = handle.read()
            target = SRC / ("nginx_" + member.rsplit("/", 1)[-1])
            target.write_bytes(data)
            rows.append({"kind": "nginx-source", "url": NGINX_TARBALL, "member": full,
                         "file": str(target.relative_to(SOURCES)),
                         "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    return rows


def main() -> None:
    SOURCES.mkdir(exist_ok=True)
    SRC.mkdir(exist_ok=True)
    records = {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "docs": [], "sources": []}
    for name, url in DOCS:
        row = fetch(name, url)
        records["docs"].append(row)
        print(f"{row['status']} {row['bytes']:>9} bytes {name} {url}")
    records["sources"].extend(copy_nginx_sources())
    records["sources"].extend(fetch_curl_sources())
    for distribution, relative in [
        ("aiohttp", "web_request.py"),
        ("aiohttp", "web_exceptions.py"),
        ("aiohttp", "streams.py"),
        ("aiohttp", "multipart.py"),
        ("starlette", "formparsers.py"),
        ("starlette", "requests.py"),
        ("fastapi", "routing.py"),
        ("gunicorn", "http/body.py"),
        ("gunicorn", "http/message.py"),
        ("gunicorn", "http/wsgi.py"),
    ]:
        row = copy_package_file(distribution, relative)
        records["sources"].append(row)
        print(f"copied {distribution} {row['version']} {relative} -> {row['file']}")
    (SOURCES / "downloads.json").write_text(json.dumps(records, indent=1) + "\n",
                                             encoding="utf-8")
    print(f"docs {len(records['docs'])}, sources {len(records['sources'])}")


if __name__ == "__main__":
    main()
