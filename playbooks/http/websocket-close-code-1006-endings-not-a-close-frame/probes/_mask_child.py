"""One aiohttp client against the masked ending, in a process of its own.

aiohttp decides which reader it imports at import time, from ``AIOHTTP_NO_EXTENSIONS``, so the
only honest way to measure both readers is two processes with different environments. This
script is the child; ``07_maskreader.py`` is the run that records it.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "sandbox"))

import aiohttp  # noqa: E402 - after sandbox/ is on the path
from aiohttp._websocket.reader import WebSocketReader  # noqa: E402
from aiohttp.helpers import NO_EXTENSIONS  # noqa: E402

import clients  # noqa: E402
import wsorigin  # noqa: E402


async def main() -> dict:
    origin = await wsorigin.Origin(0, None).start()
    try:
        observation = await clients.aiohttp(f"{origin.uri_base}/masked?c=maskreader", "masked")
    finally:
        await asyncio.sleep(0.1)
        await origin.stop()
    return {
        "reader": f"{WebSocketReader.__module__}.{WebSocketReader.__name__}",
        "no_extensions": bool(NO_EXTENSIONS),
        "aiohttp": aiohttp.__version__,
        "code": observation["code"],
        "messages": observation["messages"],
        "bytes": observation["bytes"],
        "outcome": observation["outcome"],
        "exc": observation["exc"],
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main())))
