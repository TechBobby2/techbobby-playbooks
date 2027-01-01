#!/usr/bin/env python3
"""One request to a stdlib threaded HTTP server; the handler asks for the current loop."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RESULT: dict = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - name fixed by BaseHTTPRequestHandler
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001 - recorded, not handled
            RESULT.update(outcome="raised", exc=type(exc).__name__, message=str(exc),
                          thread=threading.current_thread().name)
        else:
            RESULT.update(outcome="returned", thread=threading.current_thread().name)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")
        # The shutdown thread is created after the name above was read, so it does not
        # take the Thread-N slot the request thread received.
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    def log_message(self, *args) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    client = ("import time, urllib.request; time.sleep(0.3); "
              f"urllib.request.urlopen('http://127.0.0.1:{port}/', timeout=10).read()")
    proc = subprocess.Popen([sys.executable, "-c", client])
    server.serve_forever()
    server.server_close()
    proc.wait(timeout=20)
    if RESULT.get("outcome") == "raised":
        RESULT["result"] = (f"{RESULT['exc']}: {RESULT['message']} "
                            f"thread={RESULT['thread']}")
    else:
        RESULT["result"] = f"returned thread={RESULT.get('thread')}"
    print(json.dumps(RESULT))


if __name__ == "__main__":
    main()
