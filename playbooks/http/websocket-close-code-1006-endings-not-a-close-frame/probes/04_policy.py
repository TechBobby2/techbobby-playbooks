"""Where the library, not the server operator, chooses the code.

Two endings that only a library produces: a message above ``max_size``, and a keepalive ping
that is never answered. The origin here is websockets' own server, so the code on the wire is
the one that library ships, not one this probe wrote.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "sandbox"))

import clients  # noqa: E402 - after sandbox/ is on the path
import wireclient  # noqa: E402
import wsorigin  # noqa: E402

OUT = os.path.join(HERE, "results", "04_policy.json")
RUNS = 5
MAX_SIZE = 1024
BIG = 4096


async def main() -> None:
    import websockets

    seen = []

    async def handler(connection):
        """Read one message; the oversize one never reaches this function."""
        try:
            message = await connection.recv()
        except Exception as exc:                               # noqa: BLE001 - recorded
            seen.append({"raised": type(exc).__name__,
                         "code": _code(getattr(exc, "code", None))})
            return
        seen.append({"raised": None, "bytes": len(message)})

    server = await websockets.serve(handler, "127.0.0.1", 0, max_size=MAX_SIZE,
                                    close_timeout=1)
    port = server.sockets[0].getsockname()[1]
    oversize = {}
    for client in clients.CLIENTS:
        runs = []
        for _ in range(RUNS):
            observation = await clients.probe(client, f"ws://127.0.0.1:{port}/", "oversize")
            runs.append(observation)
        oversize[client] = {
            "runs": runs,
            "code": runs[0]["code"],
            "outcome": runs[0]["outcome"],
            "exc": runs[0]["exc"],
            "message": runs[0]["message"],
            "stable": len({json.dumps({k: v for k, v in run.items() if k != "seconds"},
                                      sort_keys=True) for run in runs}) == 1,
        }
        print(f"oversize {client:9} {runs[0]['outcome']:7} code={runs[0]['code']} "
              f"exc={'/'.join(runs[0]['exc'])}")
    server.close()
    await server.wait_closed()
    await asyncio.sleep(0.2)
    server_side = list(seen)

    # The server's keepalive, with a client that never answers a ping: the raw reader.
    quiet = await websockets.serve(lambda connection: asyncio.sleep(10), "127.0.0.1", 0,
                                   ping_interval=0.2, ping_timeout=0.2, close_timeout=1)
    quiet_port = quiet.sockets[0].getsockname()[1]
    quiet_runs = []
    for _ in range(RUNS):
        started = time.monotonic()
        record = await wireclient.observe("127.0.0.1", quiet_port, "", timeout=2.5)
        record["seconds"] = round(time.monotonic() - started, 3)
        quiet_runs.append(record)
    quiet.close()
    await quiet.wait_closed()
    wire_frames = [(frame["opcode"], frame.get("code")) for frame in quiet_runs[0]["frames"]]
    print(f"server keepalive: frames={wire_frames} ended={quiet_runs[0]['ended']}")

    result = {
        "runs_each": RUNS,
        "max_size": MAX_SIZE,
        "sent_bytes": BIG,
        "oversize": oversize,
        "server_side": server_side,
        "keepalive": {
            "runs": quiet_runs,
            "frames": wire_frames,
            "close_code": next((frame.get("code") for frame in quiet_runs[0]["frames"]
                                if frame["opcode"] == "close"), None),
            "stable": len({json.dumps({k: v for k, v in run.items() if k != "seconds"},
                                      sort_keys=True) for run in quiet_runs}) == 1,
        },
        "scenario_text": dict(wsorigin.LIB_SCENARIOS),
    }
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print("server-side:", server_side)


def _code(value):
    return int(value) if value is not None else None


if __name__ == "__main__":
    asyncio.run(main())
