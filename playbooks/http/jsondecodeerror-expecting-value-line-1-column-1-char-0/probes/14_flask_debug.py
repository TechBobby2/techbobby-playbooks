"""Flask request.get_json() on a malformed body with app.debug off and on.

flask/wrappers.py re-raises the detailed BadRequest when debug is on and a bare
BadRequest() otherwise; these cells post the same bodies to a Flask test client and
record what actually came back: the status, the media type and the description
sentence of the HTML page.

    python3 probes/14_flask_debug.py   -> results/14_flask_debug.json
"""
from __future__ import annotations

import html
import pathlib
import re
import sys
import warnings

warnings.filterwarnings("ignore")

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402

import flask  # noqa: E402

BODIES = {
    "invalid_json": ('{"name": ', "application/json"),
    "empty": ("", "application/json"),
}


def make_app(debug: bool) -> flask.Flask:
    app = flask.Flask(__name__)
    app.config["DEBUG"] = debug
    app.debug = debug

    @app.post("/items")
    def items():
        data = flask.request.get_json()
        return flask.jsonify(got=data)

    return app


def description(page: str) -> str:
    match = re.search(r"<p>(.*?)</p>", page, re.S)
    return html.unescape(match.group(1)).strip() if match else ""


def produce(app: flask.Flask, body_name: str) -> dict:
    body, content_type = BODIES[body_name]
    client = app.test_client()
    response = client.post("/items", data=body, content_type=content_type)
    page = response.get_data(as_text=True)
    return {
        "status": response.status_code,
        "content_type": response.headers.get("content-type", ""),
        "description": description(page),
        "named_the_parser": "Expecting value" in page,
        "body_head": page[:220],
    }


def main() -> None:
    runs = 7
    apps = {"off": make_app(False), "on": make_app(True)}
    cells = {}
    for flag, app in apps.items():
        for body_name in BODIES:
            name = f"debug_{flag}.{body_name}"
            cells[name] = common.repeat(lambda a=app, b=body_name: produce(a, b), runs)
            row = cells[name]
            print(f"{name:26} {row['status']} {row['content_type'][:24]:24} "
                  f"parser_named={row['named_the_parser']!s:5} {row['description'][:74]!r} "
                  f"identical={row['identical_runs']}/{runs}")
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells),
                        "flask": flask.__version__},
               "cells": cells,
               "status_same": all(cells[f"debug_off.{body_name}"]["status"]
                                  == cells[f"debug_on.{body_name}"]["status"]
                                  for body_name in BODIES)}
    out = common.save("14_flask_debug.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs, status same: "
          f"{payload['status_same']}")


if __name__ == "__main__":
    main()
