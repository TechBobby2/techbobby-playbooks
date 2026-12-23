"""Three Python HTTP clients calling .json() on the same twelve responses.

    python3 probes/04_clients.py   -> results/04_clients.json
"""
from __future__ import annotations

import http.server
import json
import pathlib
import sys
import threading
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402

RESPONSES = {
    "ok_json": (200, "application/json", b'{"ok": true}'),
    "html_502": (502, "text/html",
                 b"<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head>"
                 b"<body><h1>502 Bad Gateway</h1></body></html>"),
    "html_200": (200, "text/html", b"<html><body>Please sign in</body></html>"),
    "empty_200": (200, "application/json", b""),
    "empty_204": (204, "application/json", b""),
    "bom_json": (200, "application/json", '{"ok": true}'.encode("utf-8-sig")),
    "latin1_json": (200, "application/json; charset=latin-1",
                    '{"city": "café"}'.encode("latin-1")),
    "text_plain_json": (200, "text/plain", b'{"ok": true}'),
    "truncated_json": (200, "application/json", b'{"ok": tru'),
    "trailing_html": (200, "application/json", b'{"ok": true}<!-- -->'),
    "utf16_json": (200, "application/json", '{"ok": true}'.encode("utf-16")),
    "korean_html": (200, "text/html; charset=utf-8",
                    "<html><body>점검 중입니다</body></html>".encode("utf-8")),
}

CLIENTS = ("httpx", "requests", "urllib")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - stdlib name
        code, content_type, body = RESPONSES[self.path.lstrip("/")]
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        if code != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body and code != 204:
            self.wfile.write(body)

    def log_message(self, *args):  # silence the test log
        pass


def fetch(client: str, url: str):
    if client == "httpx":
        import httpx
        return httpx.get(url, timeout=10).json()
    if client == "requests":
        import requests
        return requests.get(url, timeout=10).json()
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read())


def produce(client: str, key: str, base: str) -> dict:
    url = f"{base}/{key}"
    try:
        value = fetch(client, url)
        outcome = {"ok": True, "value_repr": repr(value)}
    except BaseException as exc:  # noqa: BLE001
        outcome = {"ok": False, "error_type": type(exc).__name__,
                   "error_module": type(exc).__module__,
                   "error_message": str(exc), "is_json_decode_error":
                       isinstance(exc, json.JSONDecodeError)}
        if isinstance(exc, json.JSONDecodeError):
            outcome.update({"msg": exc.msg, "lineno": exc.lineno, "colno": exc.colno,
                            "pos": exc.pos})
    return {"client": client, "key": key, **outcome}


def main() -> None:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    runs = 7
    cells = {}
    try:
        for key in RESPONSES:
            for client in CLIENTS:
                name = f"{client}.{key}"
                cells[name] = common.repeat(lambda c=client, k=key: produce(c, k, base), runs)
                row = cells[name]
                detail = (f"ok {row['value_repr']}" if row["ok"]
                          else f"{row['error_type']}: {row['error_message'][:74]}")
                print(f"{name:28} {detail}  identical={row['identical_runs']}/{runs}")
    finally:
        server.shutdown()
        server.server_close()
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells), "clients": list(CLIENTS),
                        "responses": len(RESPONSES)},
               "cells": cells,
               "responses": {key: {"status": value[0], "content_type": value[1],
                                   "bytes": len(value[2])}
                             for key, value in RESPONSES.items()}}
    out = common.save("04_clients.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs")


if __name__ == "__main__":
    main()
