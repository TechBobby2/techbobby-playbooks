"""The wire: for every ending, the frames the origin wrote and the way the stream ended.

The client here is the raw reader in sandbox/wireclient.py, so nothing between the socket and
the record can rename an ending. Five runs per ending.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "sandbox"))

import wireclient  # noqa: E402 - after sandbox/ is on the path
import wsorigin  # noqa: E402

OUT = os.path.join(HERE, "results", "02_wire.json")
RUNS = 5


async def main() -> None:
    origin = await wsorigin.Origin(0).start()
    cells = {}
    for scenario in wsorigin.SCENARIOS:
        runs = []
        for _ in range(RUNS):
            runs.append(await wireclient.observe("127.0.0.1", origin.port, scenario,
                                                 timeout=2.5))
        cells[scenario] = runs
        last = runs[-1]
        print(f"{scenario:16} status={last['status']} ended={last['ended']:10} "
              f"frames={[(f['opcode'], f.get('code'), f['bytes']) for f in last['frames']]}")
    await asyncio.sleep(0.2)
    await origin.stop()
    record = {"runs_each": RUNS, "cells": cells,
              "scenarios": {name: text for name, text in wsorigin.SCENARIOS.items()}}
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, sort_keys=True)
        handle.write("\n")
    stable = sum(1 for runs in cells.values()
                 if len({json.dumps({k: v for k, v in run.items() if k != "seconds"},
                                    sort_keys=True) for run in runs}) == 1)
    print(f"cells={len(cells)} stable={stable} of {len(cells)} "
          f"({RUNS} runs each, {len(cells) * RUNS} connections)")


if __name__ == "__main__":
    asyncio.run(main())
