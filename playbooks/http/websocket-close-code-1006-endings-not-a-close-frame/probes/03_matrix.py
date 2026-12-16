"""The matrix: three clients against every ending, five runs each.

Each call carries its own query string, so the frame the client sent back can be matched to the
observation the client returned. What a client reports and what it puts on the wire are two
different columns in the write-up, and this is where both come from.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import statistics
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "sandbox"))

import clients  # noqa: E402 - after sandbox/ is on the path
import wsorigin  # noqa: E402

OUT = os.path.join(HERE, "results", "03_matrix.json")
LOG = os.path.join(HERE, "results", "03_origin_log.jsonl")
RUNS = 5
SCENARIOS = list(wsorigin.SCENARIOS)


URL = re.compile(r"ws://127\.0\.0\.1:\d+/[^'\"]*")


def normalise(value):
    """The port and the per-call query are not part of what a client reported."""
    if isinstance(value, str):
        return URL.sub("ws://origin/path", value)
    return value


def framed(record: dict | None) -> dict:
    """The close frame the client sent, and the opcodes it sent before it."""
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
    """Every connection's record is written when its handler ends, one loop turn after the call."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        have = {record["query"] for record in origin.records}
        if queries <= have:
            return
        await asyncio.sleep(0.02)


async def main() -> None:
    origin = await wsorigin.Origin(0, LOG).start()
    cells = {}
    calls = 0
    for scenario in SCENARIOS:
        for client in clients.CLIENTS:
            runs = []
            for index in range(RUNS):
                query = f"c={scenario}-{client}-{index}"
                observation = await clients.probe(client, f"{origin.uri_base}/{scenario}?"
                                                          f"{query}", scenario)
                runs.append((observation, query))
                calls += 1
            key = f"{scenario}|{client}"
            await wait_for_records(origin, {query for _, query in runs})
            records = {record["query"]: record for record in origin.records}
            observations = [observation for observation, _ in runs]
            wires = [framed(records.get(query)) for _, query in runs]
            shapes = {json.dumps({k: normalise(v) for k, v in obs.items() if k != "seconds"},
                                 sort_keys=True) for obs in observations}
            first = observations[0]
            cells[key] = {
                "scenario": scenario,
                "client": client,
                "runs": [{**obs, "wire": wire} for obs, wire in zip(observations, wires)],
                "stable": len(shapes) == 1,
                "seconds_median": round(statistics.median(obs["seconds"]
                                                          for obs in observations), 3),
                "summary": {
                    "outcome": first["outcome"],
                    "code": first["code"],
                    "reason": first["reason"],
                    "messages": first["messages"],
                    "bytes": first["bytes"],
                    "exc": first["exc"],
                    "message": normalise(first["message"]),
                    "sent_code": first["sent_code"],
                    "client_close": wires[0]["close"],
                    "client_close_stable": len({json.dumps(wire, sort_keys=True)
                                                for wire in wires}) == 1,
                },
            }
            print(f"{scenario:16} {client:9} {first['outcome']:7} code={str(first['code']):5} "
                  f"exc={'/'.join(first['exc'])[:34]:36} sent={wires[0]['close']}")

    record = {"runs_each": RUNS, "calls": calls, "scenarios": SCENARIOS,
              "clients": list(clients.CLIENTS), "cells": cells,
              "scenario_text": dict(wsorigin.SCENARIOS)}
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, sort_keys=True)
        handle.write("\n")
    await asyncio.sleep(0.3)
    await origin.stop()
    stable = sum(1 for cell in cells.values() if cell["stable"])
    wired = sum(1 for cell in cells.values() if cell["summary"]["client_close_stable"])
    print(f"cells={len(cells)} calls={calls} stable={stable} of {len(cells)} "
          f"client frame stable={wired}")


if __name__ == "__main__":
    asyncio.run(main())
