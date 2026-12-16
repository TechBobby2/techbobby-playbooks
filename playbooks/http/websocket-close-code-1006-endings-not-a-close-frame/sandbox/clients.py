"""Three WebSocket clients, each reduced to the same observation.

Every probe returns a dict rather than raising: what a client tells its caller about an ending is
the measurement, so the exception is captured as a value like any other result. The keys are the
same for all three so the matrix can be printed without knowing which library produced a row.
"""
from __future__ import annotations

import asyncio
import time

CLIENTS = ("ws_async", "ws_sync", "aiohttp")

BIG = 4096

#: The two client-side settings the measurement fixes: how long an upgrade may take, and how often a
#: keepalive ping goes out in the ending that has one.
OPEN_TIMEOUT = 1.5
KEEPALIVE_INTERVAL = 0.3


def chain(exc: BaseException) -> list[str]:
    """The classes in an exception chain, outermost first, each visited once."""
    names, seen, current = [], set(), exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        names.append(type(current).__name__)
        current = current.__cause__ or current.__context__
    return names


def observe(**fields) -> dict:
    base = {"outcome": "closed", "code": None, "reason": "", "messages": 0, "bytes": 0,
            "exc": [], "message": "", "sent_code": None, "seconds": 0.0}
    base.update(fields)
    return base


async def ws_async(uri: str, scenario: str, keepalive: bool = False) -> dict:
    import websockets
    from websockets.exceptions import ConnectionClosed
    options = {"open_timeout": OPEN_TIMEOUT, "close_timeout": 1, "ping_interval": None}
    if keepalive or scenario == "ping_timeout":
        options.update(ping_interval=KEEPALIVE_INTERVAL, ping_timeout=KEEPALIVE_INTERVAL)
    started = time.monotonic()
    try:
        async with websockets.connect(uri, **options) as ws:
            if scenario in {"oversize"}:
                await ws.send(b"x" * BIG)
            messages, size = 0, 0
            try:
                async for message in ws:
                    messages += 1
                    size += len(message)
            except ConnectionClosed as exc:
                return observe(outcome="raised", code=_int(exc.code), reason=exc.reason,
                               messages=messages, bytes=size, exc=chain(exc),
                               message=str(exc)[:200], seconds=time.monotonic() - started,
                               sent_code=_int(exc.sent.code) if exc.sent else None)
            return observe(code=_int(ws.close_code), reason=ws.close_reason or "",
                           messages=messages, bytes=size, seconds=time.monotonic() - started)
    except Exception as exc:                                   # noqa: BLE001 - it is the result
        return observe(outcome="raised", exc=chain(exc), message=str(exc)[:200],
                       seconds=time.monotonic() - started)


def ws_sync(uri: str, scenario: str, keepalive: bool = False) -> dict:
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect
    options = {"open_timeout": OPEN_TIMEOUT, "close_timeout": 1, "ping_interval": None}
    if keepalive or scenario == "ping_timeout":
        options.update(ping_interval=KEEPALIVE_INTERVAL, ping_timeout=KEEPALIVE_INTERVAL)
    started = time.monotonic()
    try:
        with connect(uri, **options) as ws:
            if scenario in {"oversize"}:
                ws.send(b"x" * BIG)
            messages, size = 0, 0
            try:
                for message in ws:
                    messages += 1
                    size += len(message)
            except ConnectionClosed as exc:
                return observe(outcome="raised", code=_int(exc.code), reason=exc.reason,
                               messages=messages, bytes=size, exc=chain(exc),
                               message=str(exc)[:200], seconds=time.monotonic() - started,
                               sent_code=_int(exc.sent.code) if exc.sent else None)
            return observe(code=_int(ws.close_code), reason=ws.close_reason or "",
                           messages=messages, bytes=size, seconds=time.monotonic() - started)
    except Exception as exc:                                   # noqa: BLE001 - it is the result
        return observe(outcome="raised", exc=chain(exc), message=str(exc)[:200],
                       seconds=time.monotonic() - started)


async def aiohttp(uri: str, scenario: str, keepalive: bool = False) -> dict:
    import aiohttp
    started = time.monotonic()
    session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4,
                                                                   sock_connect=OPEN_TIMEOUT))
    try:
        try:
            keep = keepalive or scenario == "ping_timeout"
            ws = await session.ws_connect(uri, heartbeat=KEEPALIVE_INTERVAL if keep else None)
        except Exception as exc:                               # noqa: BLE001 - handshake result
            return observe(outcome="raised", exc=chain(exc), message=str(exc)[:200],
                           seconds=time.monotonic() - started,
                           status=getattr(getattr(exc, "status", None), "real", None)
                           or getattr(exc, "status", None))
        if scenario in {"oversize"}:
            await ws.send_bytes(b"x" * BIG)
        messages, size = 0, 0
        try:
            async for message in ws:
                if message.type == aiohttp.WSMsgType.TEXT:
                    messages += 1
                    size += len(message.data)
                elif message.type == aiohttp.WSMsgType.BINARY:
                    messages += 1
                    size += len(message.data)
                elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    break
            if not ws.closed:
                await ws.close()
        except Exception as exc:                               # noqa: BLE001 - it is the result
            return observe(outcome="raised", code=ws.close_code, exc=chain(exc),
                           message=str(exc)[:200], messages=messages, bytes=size,
                           seconds=time.monotonic() - started)
        return observe(code=ws.close_code, messages=messages, bytes=size,
                       message=_str(ws.exception()), seconds=time.monotonic() - started)
    finally:
        await session.close()


def _int(code):
    return int(code) if code is not None else None


def _str(exc) -> str:
    return "" if exc is None else f"{type(exc).__name__}: {exc}"[:200]


async def probe(client: str, uri: str, scenario: str, keepalive: bool = False) -> dict:
    if client == "ws_async":
        return await ws_async(uri, scenario, keepalive)
    if client == "ws_sync":
        return await asyncio.to_thread(ws_sync, uri, scenario, keepalive)
    if client == "aiohttp":
        return await aiohttp(uri, scenario, keepalive)
    raise ValueError(client)
