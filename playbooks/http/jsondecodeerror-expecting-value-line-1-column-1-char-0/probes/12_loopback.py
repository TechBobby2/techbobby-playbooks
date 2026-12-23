"""The same two FastAPI failures over a real loopback socket: uvicorn on 127.0.0.1.

The 21 cells in 05_servers.json come from the frameworks' in-process test clients (no
socket, no server process). This probe starts the same two FastAPI routes in uvicorn on a
loopback port, posts the `invalid_json` body seven times to each with httpx, and compares
status, media type and detail with the in-process record.

    python3 probes/12_loopback.py   -> results/12_loopback.json
"""
from __future__ import annotations

import json
import pathlib
import socket
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from pydantic import BaseModel  # noqa: E402

BODY = ('{"name": ', "application/json")
RUNS = 7

app = FastAPI()


class Item(BaseModel):
    name: str
    qty: int = 1


@app.post("/items")
def create(item: Item):
    return {"got": item.name}


@app.post("/raw")
async def raw(request: Request):
    data = await request.json()
    return {"keys": list(data)}


def summarise(status: int, content_type: str, text: str, server: str | None) -> dict:
    record = {"status": status, "content_type": content_type, "body_head": text[:220],
              "server": server or "—", "detail_type": None, "detail_loc": None,
              "detail_msg": None, "detail_error": None}
    try:
        parsed = json.loads(text)
    except Exception:  # noqa: BLE001
        return record
    detail = parsed.get("detail") if isinstance(parsed, dict) else None
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        first = detail[0]
        record["detail_type"] = first.get("type")
        record["detail_loc"] = ".".join(str(part) for part in (first.get("loc") or []))
        record["detail_msg"] = first.get("msg")
        ctx = first.get("ctx") or {}
        record["detail_error"] = ctx.get("error") if isinstance(ctx, dict) else None
    return record


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main() -> None:
    port = free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started:
        if time.time() > deadline:
            raise SystemExit("uvicorn did not start on the loopback port")
        time.sleep(0.02)

    cells = {}
    try:
        for target, path in (("fastapi_items", "/items"), ("fastapi_raw", "/raw")):
            name = f"{target}.invalid_json"

            def call(path=path):
                body, content_type = BODY
                # One fresh connection per call: uvicorn closes the socket after an unhandled
                # exception, and a pooled client would meet the reset on the next request.
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
                    response = client.post(path, content=body,
                                           headers={"Content-Type": content_type})
                return summarise(response.status_code,
                                 response.headers.get("content-type", "") or "",
                                 response.text, response.headers.get("server"))

            cells[name] = common.repeat(call, RUNS)
            print(f"{name:30} {cells[name]['status']} {cells[name]['content_type']} "
                  f"server={cells[name]['server']} detail={cells[name]['detail_type']} "
                  f"identical={cells[name]['identical_runs']}/{RUNS}")
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    inprocess = json.loads((ROOT / "results" / "05_servers.json").read_text(encoding="utf-8"))
    matches = {}
    for name, cell in cells.items():
        before = inprocess["cells"][name]
        same = all(cell[key] == before[key] for key in
                   ("status", "detail_type", "detail_loc", "detail_msg", "detail_error",
                    "body_head"))
        same = same and (cell["content_type"].split(";")[0]
                         == before["content_type"].split(";")[0])
        matches[name] = same
    payload = {"meta": {"cells": len(cells), "runs_each": RUNS,
                        "runs_total": RUNS * len(cells), "server": f"uvicorn {uvicorn.__version__}",
                        "host": "127.0.0.1", "port": port, "client": f"httpx {httpx.__version__}"},
               "cells": cells, "matches_inprocess": matches}
    out = common.save("12_loopback.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {RUNS} runs over 127.0.0.1:{port}, "
          f"matches in-process: {matches}")


if __name__ == "__main__":
    main()
