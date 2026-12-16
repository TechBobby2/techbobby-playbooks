"""The intermediary: an idle timeout in front of a healthy origin.

A reverse proxy that does not speak WebSocket closes a quiet connection with nothing but a FIN.
The client has no close frame to read, so it reports 1006; the origin never wrote anything. This
probe measures that, and the same proxy with a client that keeps talking.
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "sandbox"))

import clients  # noqa: E402 - after sandbox/ is on the path
import intermediary  # noqa: E402
import wsorigin  # noqa: E402

OUT = os.path.join(HERE, "results", "05_proxy.json")
RUNS = 5
IDLE = 0.6


async def case(origin, client: str, keepalive: bool, label: str) -> dict:
    proxy = await intermediary.Intermediary(("127.0.0.1", origin.port), idle=IDLE).start()
    runs = []
    for index in range(RUNS):
        query = f"c={label}-{client}-{index}"
        observation = await clients.probe(client, f"ws://127.0.0.1:{proxy.port}/silent?{query}",
                                          "silent", keepalive=keepalive)
        record = None
        for _ in range(150):
            record = next((item for item in origin.records if item["query"] == query), None)
            if record is not None:
                break
            await asyncio.sleep(0.02)
        runs.append({**observation,
                     "origin_close_frames": [frame["code"] for frame in (record or {}).get("received", [])
                                             if frame["opcode"] == wsorigin.FRAME_CLOSE],
                     "origin_frames": [frame["opcode"] for frame in (record or {}).get("received", [])],
                     "origin_received_eof": bool((record or {}).get("received_eof"))})
    await proxy.stop()
    stable = len({json.dumps({k: v for k, v in run.items() if k != "seconds"}, sort_keys=True)
                  for run in runs}) == 1
    summary = {"code": runs[0]["code"], "outcome": runs[0]["outcome"], "exc": runs[0]["exc"],
               "message": runs[0]["message"],
               "seconds_median": round(statistics.median(run["seconds"] for run in runs), 3),
               "origin_frames": runs[0]["origin_frames"],
               "origin_close_frames": runs[0]["origin_close_frames"],
               "origin_received_eof": runs[0]["origin_received_eof"], "stable": stable}
    print(f"{label:10} {client:9} code={runs[0]['code']} {runs[0]['outcome']:7} "
          f"{summary['seconds_median']}s origin_saw={runs[0]['origin_frames']} stable={stable}")
    return {"runs": runs, "summary": summary}


async def main() -> None:
    origin = await wsorigin.Origin(0).start()
    cells = {}
    for client in clients.CLIENTS:
        cells[f"idle|{client}"] = await case(origin, client, False, "idle")
    for client in clients.CLIENTS:
        cells[f"keepalive|{client}"] = await case(origin, client, True, "keepalive")
    await asyncio.sleep(0.2)
    await origin.stop()
    result = {"runs_each": RUNS, "idle_seconds": IDLE, "cells": cells,
              "proxied_path": "silent", "origin": "wsorigin.Origin"}
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=1, sort_keys=True)
        handle.write("\n")
    stable = sum(1 for cell in cells.values() if cell["summary"]["stable"])
    print(f"cells={len(cells)} stable={stable} of {len(cells)}")


if __name__ == "__main__":
    asyncio.run(main())
