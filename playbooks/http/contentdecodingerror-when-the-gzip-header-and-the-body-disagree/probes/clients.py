"""Six HTTP clients, each asked for the same URL and reduced to one outcome record.

The outcome keeps what a program can see: whether the call raised (or curl exited non-zero),
the exception class and message, the status, the body length and a hash. The runner
(02_cells.py) turns that into a code: decoded, partial, raw, empty, unchanged or error.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import tempfile
import urllib.error
import urllib.request

import aiohttp
import httpx
import requests
import urllib3

from cells import PAYLOAD

CLIENTS = ("requests", "urllib3", "httpx", "aiohttp", "urllib", "curl")
VERSIONS = {
    "requests": requests.__version__,
    "urllib3": urllib3.__version__,
    "httpx": httpx.__version__,
    "aiohttp": aiohttp.__version__,
    "urllib": "stdlib",
    "curl": subprocess.run(["curl", "--version"], capture_output=True, text=True)
    .stdout.splitlines()[0].split(" (")[0],
}


class ClientFailure(Exception):
    """A non-zero curl exit, carried as an error with its exit code."""

    def __init__(self, returncode: int, message: str) -> None:
        super().__init__(message)
        self.returncode = returncode
        self.message = message


def _fetch_requests(url: str) -> dict:
    response = requests.get(url, timeout=15)
    return {"status": response.status_code, "body": response.content}


def _fetch_urllib3(url: str) -> dict:
    pool = urllib3.PoolManager()
    response = pool.request("GET", url, timeout=15, preload_content=True, redirect=False)
    return {"status": response.status, "body": response.data}


def _fetch_httpx(url: str) -> dict:
    response = httpx.get(url, timeout=15)
    return {"status": response.status_code, "body": response.content}


def _fetch_aiohttp(url: str) -> dict:
    async def go() -> dict:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as response:
                body = await response.read()
                return {"status": response.status, "body": body}
    return asyncio.run(go())


def _fetch_urllib(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=15) as response:
        return {"status": response.status, "body": response.read()}


def _fetch_curl(url: str) -> dict:
    handle, path = tempfile.mkstemp(prefix="cellcurl-")
    os.close(handle)
    try:
        done = subprocess.run(
            ["curl", "-sS", "--compressed", "-o", path, "-w", "%{http_code}", url],
            capture_output=True, text=True, timeout=30)
        with open(path, "rb") as body_file:
            body = body_file.read()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if done.returncode != 0:
        message = " ".join(done.stderr.split())
        raise ClientFailure(done.returncode, message)
    status = int(done.stdout.strip() or 0)
    return {"status": status, "body": body}


def _fetch_requests_head(url: str) -> dict:
    response = requests.head(url, timeout=15)
    return {"status": response.status_code, "body": response.content}


def _fetch_urllib3_head(url: str) -> dict:
    pool = urllib3.PoolManager()
    response = pool.request("HEAD", url, timeout=15, preload_content=True, redirect=False)
    return {"status": response.status, "body": response.data}


def _fetch_httpx_head(url: str) -> dict:
    response = httpx.head(url, timeout=15)
    return {"status": response.status_code, "body": response.content}


def _fetch_aiohttp_head(url: str) -> dict:
    async def go() -> dict:
        async with aiohttp.ClientSession() as session:
            async with session.head(url, timeout=aiohttp.ClientTimeout(total=15)) as response:
                body = await response.read()
                return {"status": response.status, "body": body}
    return asyncio.run(go())


def _fetch_urllib_head(url: str) -> dict:
    request = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(request, timeout=15) as response:
        return {"status": response.status, "body": response.read()}


def _fetch_curl_head(url: str) -> dict:
    # curl --head writes the response headers to -o; a HEAD response has no body bytes.
    done = subprocess.run(
        ["curl", "-sS", "--compressed", "--head", "-o", os.devnull, "-w", "%{http_code}", url],
        capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        message = " ".join(done.stderr.split())
        raise ClientFailure(done.returncode, message)
    status = int(done.stdout.strip() or 0)
    return {"status": status, "body": b""}


FETCH = {
    "requests": _fetch_requests,
    "urllib3": _fetch_urllib3,
    "httpx": _fetch_httpx,
    "aiohttp": _fetch_aiohttp,
    "urllib": _fetch_urllib,
    "curl": _fetch_curl,
}

FETCH_HEAD = {
    "requests": _fetch_requests_head,
    "urllib3": _fetch_urllib3_head,
    "httpx": _fetch_httpx_head,
    "aiohttp": _fetch_aiohttp_head,
    "urllib": _fetch_urllib_head,
    "curl": _fetch_curl_head,
}


def _chain(exc: BaseException) -> list[str]:
    names: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        names.append(f"{type(current).__module__}.{type(current).__name__}")
        current = current.__cause__ or current.__context__
    return names


def _clean(message: str, url: str) -> str:
    text = message.replace(url, "<url>")
    return " ".join(text.split())


def run(client: str, url: str, payload: bytes = PAYLOAD, method: str = "GET") -> dict:
    """Call one client and return a JSON-ready outcome; never raises."""
    fetchers = FETCH_HEAD if method == "HEAD" else FETCH
    try:
        result = fetchers[client](url)
    except ClientFailure as exc:
        return {
            "ok": False, "status": None, "error_type": "curl exit", "error_class": "",
            "error_message": _clean(exc.message, url), "error_chain": [],
            "returncode": exc.returncode, "body_len": 0, "body_sha256_16": "",
            "matches_payload": False, "is_payload_prefix": False, "starts_gzip": False,
            "body_head": "",
        }
    except BaseException as exc:                                      # noqa: BLE001
        status = getattr(exc, "code", None) if isinstance(exc, urllib.error.HTTPError) else None
        return {
            "ok": False, "status": status if isinstance(status, int) else None,
            "error_type": type(exc).__name__,
            "error_class": f"{type(exc).__module__}.{type(exc).__name__}",
            "error_message": _clean(str(exc), url), "error_chain": _chain(exc),
            "returncode": None, "body_len": 0, "body_sha256_16": "",
            "matches_payload": False, "is_payload_prefix": False, "starts_gzip": False,
            "body_head": "",
        }
    body = result["body"]
    return {
        "ok": True, "status": result["status"], "error_type": "", "error_class": "",
        "error_message": "", "error_chain": [], "returncode": 0,
        "body_len": len(body), "body_sha256_16": hashlib.sha256(body).hexdigest()[:16],
        "matches_payload": body == payload,
        "is_payload_prefix": len(body) < len(payload) and payload.startswith(body),
        "starts_gzip": body[:2] == b"\x1f\x8b",
        "body_head": body[:8].hex(),
    }


def code(outcome: dict, raw_sha16: str, raw_len: int) -> str:
    """One word for what the client returned: the code the tables print."""
    if not outcome["ok"]:
        return "error"
    body_sha = outcome["body_sha256_16"]
    if outcome["body_len"] == 0:
        return "empty"
    if outcome["matches_payload"] and body_sha != raw_sha16:
        return "decoded"
    if body_sha == raw_sha16 and outcome["matches_payload"]:
        return "unchanged"
    if body_sha == raw_sha16:
        return "raw"
    if outcome["is_payload_prefix"]:
        return "partial"
    if outcome["starts_gzip"]:
        return "gzip_left"
    return "other"
