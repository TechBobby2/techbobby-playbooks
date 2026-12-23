"""What FastAPI, a raw await request.json() and Flask answer to malformed JSON bodies.

    python3 probes/05_servers.py   -> results/05_servers.json
"""
from __future__ import annotations

import json
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore")

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import BaseModel  # noqa: E402
import flask  # noqa: E402

BODIES = {
    "valid": ('{"name": "x"}', "application/json"),
    "invalid_json": ('{"name": ', "application/json"),
    "empty": ("", "application/json"),
    "text_plain": ('{"name": "x"}', "text/plain"),
    "null": ("null", "application/json"),
    "array": ("[]", "application/json"),
    "wrong_type": ('{"name": 5}', "application/json"),
}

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


flask_app = flask.Flask(__name__)


@flask_app.post("/items")
def flask_create():
    data = flask.request.get_json()
    return flask.jsonify(got=data)


def summarise(status: int, content_type: str, text: str) -> dict:
    record = {"status": status, "content_type": content_type, "body_head": text[:220],
              "detail_type": None, "detail_loc": None, "detail_msg": None,
              "detail_error": None}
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


def produce(target: str, body_name: str, api: TestClient, flask_client) -> dict:
    body, content_type = BODIES[body_name]
    if target in ("fastapi_items", "fastapi_raw"):
        path = "/items" if target == "fastapi_items" else "/raw"
        response = api.post(path, content=body, headers={"Content-Type": content_type})
        return {"target": target, "body": body_name,
                **summarise(response.status_code, response.headers.get("content-type", ""),
                            response.text)}
    response = flask_client.post("/items", data=body, content_type=content_type)
    return {"target": target, "body": body_name,
            **summarise(response.status_code, response.headers.get("content-type", ""),
                        response.get_data(as_text=True))}


def main() -> None:
    api = TestClient(app, raise_server_exceptions=False)
    flask_client = flask_app.test_client()
    runs = 7
    cells = {}
    for target in ("fastapi_items", "fastapi_raw", "flask_items"):
        for body_name in BODIES:
            name = f"{target}.{body_name}"
            cells[name] = common.repeat(
                lambda t=target, b=body_name: produce(t, b, api, flask_client), runs)
            row = cells[name]
            print(f"{name:30} {row['status']} {row['content_type'][:30]:30} "
                  f"{row['detail_type'] or ''} {row['detail_msg'] or row['body_head'][:40]}  "
                  f"identical={row['identical_runs']}/{runs}")
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells), "targets": 3, "bodies": len(BODIES)},
               "cells": cells,
               "frameworks": {"fastapi": __import__("fastapi").__version__,
                              "starlette": __import__("starlette").__version__,
                              "flask": flask.__version__,
                              "pydantic": __import__("pydantic").__version__}}
    out = common.save("05_servers.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs")


if __name__ == "__main__":
    main()
