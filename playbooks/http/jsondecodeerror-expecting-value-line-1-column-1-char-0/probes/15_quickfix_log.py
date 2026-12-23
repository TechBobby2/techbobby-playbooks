"""Record the log line load_json writes for the BOM response the text path refuses.

    python3 probes/15_quickfix_log.py   # local server + requests -> results/15_quickfix_log.json
"""
from __future__ import annotations

import http.server
import json
import pathlib
import sys
import threading

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "15_quickfix_log.json"
sys.path.insert(0, str(ROOT / "sandbox"))

BOM_JSON = '{"ok": true}'.encode("utf-8-sig")
RUNS = 7


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(BOM_JSON)))
        self.end_headers()
        self.wfile.write(BOM_JSON)

    def log_message(self, *args):
        pass


class Capture:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def warning(self, fmt: str, *args) -> None:
        self.lines.append(fmt % args)


def main() -> None:
    import requests
    from quickfix import load_json

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/bom_json"
    lines: list[str] = []
    raised: list[str] = []
    responses: list[tuple[int, str, int]] = []
    try:
        for _ in range(RUNS):
            response = requests.get(url, timeout=10)
            log = Capture()
            try:
                load_json(response, log)
            except ValueError as exc:
                raised.append(type(exc).__name__)
            responses.append((response.status_code,
                              response.headers.get("content-type"), len(response.content)))
            lines.append(log.lines[0] if log.lines else "")
    finally:
        server.shutdown()
        server.server_close()
    record = {
        "request": "GET /bom_json (HTTP 200 application/json, UTF-8 BOM), then load_json(response, log)",
        "runs": RUNS,
        "identical_runs": sum(1 for line in lines if line == lines[0]),
        "status": responses[0][0],
        "content_type": responses[0][1],
        "bytes": responses[0][2],
        "client_raised": raised[0],
        "line": lines[0],
        "valid_json_claim": "valid JSON" in lines[0],
        "has_client_raised": "client raised" in lines[0],
        "has_bytes_parse": "bytes parse: {'ok': True}" in lines[0],
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(record["line"])
    print(json.dumps({key: record[key] for key in
                      ("runs", "identical_runs", "status", "content_type", "bytes",
                       "client_raised", "valid_json_claim", "has_client_raised",
                       "has_bytes_parse")}, indent=1))


if __name__ == "__main__":
    main()
