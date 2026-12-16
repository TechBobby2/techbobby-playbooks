"""What a client does when a peer sends the one code that may not be sent.

RFC 6455 section 7.4.1 reserves 1006 for the absence of a close frame and forbids an endpoint
to put it in one, so no conforming origin produces this ending. That is why the record cannot
answer the question from the matrix: the eighteen endings there are the ones a real origin can
produce. This probe writes the forbidden frame itself, points all three clients at it five
times each, and records what each one did with it, including the close frame the client put
back on the wire.

It also records the two library rules the measurement rests on, read from the installed
sources: the set websockets checks a received close code against, and the set aiohttp checks
it against. The numbers in those sets are what separate the two answers, so they are counted
here rather than remembered.

The ending is not added to SCENARIOS on purpose: the matrix is the set of endings an operator
can meet, and this one is a protocol violation. It sits beside the matrix the way the max_size
test does, with its own record file and its own paragraph in the write-up.
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import statistics
import sys
import time

import aiohttp

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "sandbox"))

import clients  # noqa: E402 - after sandbox/ is on the path
import closecodes  # noqa: E402
import wsorigin  # noqa: E402

OUT = os.path.join(HERE, "results", "08_reserved_1006.json")
LOG = os.path.join(HERE, "results", "08_reserved_1006_origin.jsonl")
RUNS = 5
ENDING = "reserved_1006"
SITE = pathlib.Path(aiohttp.__file__).resolve().parent.parent

#: The lines that decide the answer, each looked up in the installed file rather than typed.
WANTED = {
    "aiohttp_allow": ("aiohttp/_websocket/reader_py.py",
                      "ALLOWED_CLOSE_CODES: set[int] = {int(i) for i in WSCloseCode}"),
    "aiohttp_check": ("aiohttp/_websocket/reader_py.py",
                      "if close_code < 3000 and close_code not in ALLOWED_CLOSE_CODES:"),
    "aiohttp_invalid": ("aiohttp/_websocket/reader_py.py", "f\"Invalid close code: {close_code}\","),
    "ws_check": ("websockets/frames.py",
                 "if not (self.code in EXTERNAL_CLOSE_CODES or 3000 <= self.code < 5000):"),
    "ws_invalid": ("websockets/frames.py", "raise ProtocolError(\"invalid status code\")"),
}


def framed(record: dict | None) -> dict:
    """The close frame the client sent back, and the opcodes it sent before it."""
    if not record:
        return {"close": None, "reason": "", "opcodes": []}
    close = {"code": None, "reason": ""}
    opcodes = []
    for item in record.get("received", []):
        opcodes.append(item["opcode"])
        if item["opcode"] == wsorigin.FRAME_CLOSE:
            close = {"code": item["code"], "reason": item["reason"]}
    return {"close": close["code"], "reason": close["reason"], "opcodes": opcodes}


async def wait_for_records(origin, queries: set[str], timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if queries <= {record["query"] for record in origin.records}:
            return
        await asyncio.sleep(0.02)


def library_rules() -> dict:
    """The two allow-lists, counted from the modules, and the line each check sits on."""
    import aiohttp
    from websockets import frames

    aiohttp_codes = {int(code) for code in aiohttp.WSCloseCode}
    external = {int(code) for code in frames.EXTERNAL_CLOSE_CODES}
    located = {}
    for key, (name, needle) in WANTED.items():
        text = (SITE / name).read_text(encoding="utf-8").split("\n")
        hits = [number for number, line in enumerate(text, start=1) if needle in line]
        if not hits:
            raise SystemExit(f"{key}: no line of {name} contains {needle!r}")
        located[key] = hits[0]
    return {
        "aiohttp": {"codes": len(aiohttp_codes), "has_1006": 1006 in aiohttp_codes,
                    "has_1005": 1005 in aiohttp_codes, "has_1015": 1015 in aiohttp_codes},
        "websockets": {"codes": len(external), "has_1006": 1006 in external,
                       "has_1005": 1005 in external, "has_1015": 1015 in external},
        "lines": located,
        "files": {key: name for key, (name, _) in WANTED.items()},
    }


def send_side() -> dict:
    """websockets validating its own outgoing close frame, without a connection."""
    from websockets.exceptions import ProtocolError
    from websockets.frames import Close
    try:
        Close(1006, "reserved").serialize()
    except ProtocolError as exc:
        return {"raised": type(exc).__name__, "message": str(exc),
                "valid_example_bytes": len(Close(1000, "done").serialize())}
    return {"raised": None, "message": "", "valid_example_bytes": None}


async def main() -> None:
    origin = await wsorigin.Origin(0, LOG).start()
    cells = {}
    calls = 0
    for client in clients.CLIENTS:
        runs = []
        for index in range(RUNS):
            query = f"c={ENDING}-{client}-{index}"
            observation = await clients.probe(client, f"{origin.uri_base}/{ENDING}?{query}", ENDING)
            runs.append((observation, query))
            calls += 1
        await wait_for_records(origin, {query for _, query in runs})
        records = {record["query"]: record for record in origin.records}
        observations = [observation for observation, _ in runs]
        wires = [framed(records.get(query)) for _, query in runs]
        shapes = {json.dumps({key: value for key, value in obs.items() if key != "seconds"},
                             sort_keys=True) for obs in observations}
        first = observations[0]
        cells[client] = {
            "runs": [{**obs, "wire": wire} for obs, wire in zip(observations, wires)],
            "stable": len(shapes) == 1,
            "seconds_median": round(statistics.median(obs["seconds"] for obs in observations), 3),
            "summary": {
                "outcome": first["outcome"],
                "code": first["code"],
                "reason": first["reason"],
                "messages": first["messages"],
                "bytes": first["bytes"],
                "exc": first["exc"],
                "message": first["message"],
                "sent_code": first["sent_code"],
                "client_close": wires[0]["close"],
                "client_opcodes": wires[0]["opcodes"],
                "client_close_stable": len({json.dumps(wire, sort_keys=True)
                                            for wire in wires}) == 1,
                "kind": closecodes.classify(first).kind,
            },
        }
        summary = cells[client]["summary"]
        print(f"{client:9} {summary['outcome']:7} code={str(summary['code']):5} "
              f"sent={str(summary['sent_code']):5} wire={str(summary['client_close']):5} "
              f"exc={'/'.join(summary['exc'])[:36]:38} kind={summary['kind']}")

    rules = library_rules()
    record = {
        "ending": ENDING,
        "runs_each": RUNS,
        "calls": calls,
        "origin_frame": next(record for record in origin.records
                             if record["ending"] == ENDING)["sent"],
        "cells": cells,
        "rules": rules,
        "send_side": send_side(),
        "stable": sum(1 for cell in cells.values() if cell["stable"]),
        "websockets_refuses": all(cells[client]["summary"]["code"] == 1006
                                 and cells[client]["summary"]["sent_code"] == 1002
                                 for client in ("ws_async", "ws_sync")),
        "aiohttp_refuses": cells["aiohttp"]["summary"]["sent_code"] is not None,
    }
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, sort_keys=True)
        handle.write("\n")
    await asyncio.sleep(0.3)
    await origin.stop()
    print(f"cells={len(cells)} calls={calls} stable={record['stable']} of {len(cells)} "
          f"websockets_refuses={record['websockets_refuses']} "
          f"aiohttp_refuses={record['aiohttp_refuses']}")
    print(f"allow-lists: websockets {rules['websockets']} aiohttp {rules['aiohttp']} "
          f"lines {rules['lines']}")


if __name__ == "__main__":
    asyncio.run(main())
