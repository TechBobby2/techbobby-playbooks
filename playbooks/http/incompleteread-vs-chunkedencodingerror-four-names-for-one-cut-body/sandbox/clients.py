"""One call of each client against one ending, with everything the caller can see."""
from __future__ import annotations

import asyncio
import collections
import socket
import time
from typing import Any

import aiohttp
import http.client
import httpx
import requests
from urllib3.util.retry import Retry

TIMEOUT_S = 1.0

#: The outermost exception of the last calls, kept alive for a probe that needs to look at
#: attributes a JSON record cannot hold: ``.partial`` is a bytes object on the standard library's
#: ``IncompleteRead`` and an int on urllib3's, and only the live object says which.
RECENT: collections.deque = collections.deque(maxlen=16)


def chain(exc: BaseException) -> list[dict[str, Any]]:
    """The exception and every cause below it, each one as the client raised it.

    ``partial`` is recorded as a count whatever shape the stack used: the standard library keeps
    the bytes themselves on ``.partial`` and urllib3 keeps an int, so the record says both the
    count and which of the two it was.
    """
    RECENT.append(exc)
    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        raw = getattr(current, "partial", None)
        if isinstance(raw, (bytes, bytearray)):
            partial, partial_type = len(raw), "bytes"
        elif isinstance(raw, int) and not isinstance(raw, bool):
            partial, partial_type = raw, "int"
        else:
            partial, partial_type = None, None
        expected = getattr(current, "expected", None)
        rows.append({
            "module": type(current).__module__,
            "class": type(current).__name__,
            "message": str(current)[:240],
            "args": repr(current.args)[:240],
            "partial": partial,
            "partial_type": partial_type,
            "expected": expected if isinstance(expected, int) else None,
        })
        current = current.__cause__ or current.__context__
    return rows


def http_client(base: str, ending: str) -> dict[str, Any]:
    received = 0
    started = time.monotonic()
    try:
        connection = http.client.HTTPConnection("127.0.0.1", int(base.rsplit(":", 1)[1]),
                                                timeout=TIMEOUT_S)
        connection.request("GET", f"/s/{ending}")
        response = connection.getresponse()
        body = response.read()
        received = len(body)
        connection.close()
        return {"outcome": "ok", "received": received, "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001 - the point is which class arrives
        return {"outcome": "raised", "received": received, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


def http_amt(base: str, ending: str) -> dict[str, Any]:
    """read(64) in a loop, the shape every copy-to-file helper uses."""
    received = 0
    started = time.monotonic()
    try:
        connection = http.client.HTTPConnection("127.0.0.1", int(base.rsplit(":", 1)[1]),
                                                timeout=TIMEOUT_S)
        connection.request("GET", f"/s/{ending}")
        response = connection.getresponse()
        while True:
            piece = response.read(64)
            if not piece:
                break
            received += len(piece)
        connection.close()
        return {"outcome": "ok", "received": received, "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": received, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


def requests_buffered(base: str, ending: str) -> dict[str, Any]:
    started = time.monotonic()
    session = requests.Session()
    try:
        response = session.get(f"{base}/s/{ending}", timeout=TIMEOUT_S)
        return {"outcome": "ok", "received": len(response.content),
                "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": None, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}
    finally:
        session.close()


def requests_streamed(base: str, ending: str) -> dict[str, Any]:
    received = 0
    started = time.monotonic()
    session = requests.Session()
    try:
        response = session.get(f"{base}/s/{ending}", timeout=TIMEOUT_S, stream=True)
        for piece in response.iter_content(chunk_size=64):
            received += len(piece)
        return {"outcome": "ok", "received": received,
                "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": received, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}
    finally:
        session.close()


def httpx_buffered(base: str, ending: str) -> dict[str, Any]:
    started = time.monotonic()
    try:
        with httpx.Client(timeout=TIMEOUT_S) as client:
            response = client.get(f"{base}/s/{ending}")
            return {"outcome": "ok", "received": len(response.content),
                    "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": None, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


def httpx_streamed(base: str, ending: str) -> dict[str, Any]:
    received = 0
    started = time.monotonic()
    try:
        with httpx.Client(timeout=TIMEOUT_S) as client:
            with client.stream("GET", f"{base}/s/{ending}") as response:
                for piece in response.iter_raw():
                    received += len(piece)
        return {"outcome": "ok", "received": received,
                "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": received, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


async def _httpx_async(base: str, ending: str) -> dict[str, Any]:
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            response = await client.get(f"{base}/s/{ending}")
            return {"outcome": "ok", "received": len(response.content),
                    "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": None, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


def httpx_async(base: str, ending: str) -> dict[str, Any]:
    return asyncio.run(_httpx_async(base, ending))


async def _aiohttp_buffered(base: str, ending: str) -> dict[str, Any]:
    started = time.monotonic()
    timeout = aiohttp.ClientTimeout(total=TIMEOUT_S, sock_read=TIMEOUT_S)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{base}/s/{ending}") as response:
                body = await response.read()
                return {"outcome": "ok", "received": len(body),
                        "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": None, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


async def _aiohttp_streamed(base: str, ending: str) -> dict[str, Any]:
    received = 0
    started = time.monotonic()
    timeout = aiohttp.ClientTimeout(total=TIMEOUT_S, sock_read=TIMEOUT_S)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{base}/s/{ending}") as response:
                async for piece in response.content.iter_chunked(64):
                    received += len(piece)
        return {"outcome": "ok", "received": received,
                "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "received": received, "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


def aiohttp_buffered(base: str, ending: str) -> dict[str, Any]:
    return asyncio.run(_aiohttp_buffered(base, ending))


def aiohttp_streamed(base: str, ending: str) -> dict[str, Any]:
    return asyncio.run(_aiohttp_streamed(base, ending))


CLIENTS = {
    "http.client read()": http_client,
    "http.client read(64) loop": http_amt,
    "requests (buffered)": requests_buffered,
    "requests (streamed)": requests_streamed,
    "httpx (buffered)": httpx_buffered,
    "httpx (streamed)": httpx_streamed,
    "httpx AsyncClient": httpx_async,
    "aiohttp (buffered)": aiohttp_buffered,
    "aiohttp (streamed)": aiohttp_streamed,
}


def retry_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(total=2, connect=0, read=0, redirect=0, status=0, backoff_factor=0.0,
                  allowed_methods=None, raise_on_status=False)
    adapter = requests.adapters.HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    return session


def requests_retried(base: str, ending: str, method: str = "GET") -> dict[str, Any]:
    """A requests call with two body retries allowed; the origin counts what arrived."""
    session = retry_session()
    started = time.monotonic()
    try:
        response = session.request(method, f"{base}/s/{ending}", timeout=TIMEOUT_S,
                                   data=b"field=value" if method == "POST" else None)
        return {"outcome": "ok", "status": response.status_code,
                "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}
    finally:
        session.close()


def httpx_retried(base: str, ending: str, method: str = "GET") -> dict[str, Any]:
    transport = httpx.HTTPTransport(retries=2)
    started = time.monotonic()
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT_S) as client:
            response = client.request(method, f"{base}/s/{ending}",
                                      content=b"field=value" if method == "POST" else None)
            return {"outcome": "ok", "status": response.status_code,
                    "elapsed_ms": (time.monotonic() - started) * 1000}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "chain": chain(exc),
                "elapsed_ms": (time.monotonic() - started) * 1000}


def socket_errors() -> dict[str, int]:
    """The host's own limits, so a timeout can be told apart from a truncation."""
    return {"default_timeout": socket.getdefaulttimeout() or -1}
