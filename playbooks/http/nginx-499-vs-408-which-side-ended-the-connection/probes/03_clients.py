"""What a plain client sees: curl's exit code and its own words, next to the line the server wrote.

Four cases, five runs each. The point is the gap between them: a 499 is not a code curl ever
reports, because curl is the side that left.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

import shutil
import socket
import subprocess
import threading
import time

from closer import Edge
from measure import write
from origin import Origin

RUNS = 5
CURL = shutil.which("curl") or "/usr/bin/curl"
SLOW = 2.0


def run_curl(args: list[str], timeout: float = 8.0, data: bytes | None = None) -> dict:
    """curl with its status code appended to stdout, so both views come from one run."""
    done = subprocess.run([CURL, "-sS", "--no-progress-meter", "-w", "\\n%{http_code}"]
                          + args, capture_output=True, timeout=timeout, input=data)
    stdout = (done.stdout or b"").decode("latin-1")
    code = stdout.rsplit("\n", 1)[-1].strip() if stdout else ""
    return {"exit": done.returncode,
            "stderr": (done.stderr or b"").decode("latin-1").strip().replace("\n", " | "),
            "stdout_bytes": len(stdout), "http_code": code or None}


def case(name: str) -> dict:
    if name == "empty_reply":
        listener = socket.create_server(("127.0.0.1", 0))
        port = listener.getsockname()[1]

        def accept_and_close() -> None:
            conn, _ = listener.accept()
            conn.close()
            listener.close()

        threading.Thread(target=accept_and_close, daemon=True).start()
        result = run_curl([f"http://127.0.0.1:{port}/"])
        time.sleep(0.1)
        return {"curl": result, "statuses": [], "errors": []}

    delay = SLOW if name == "abort_slow_upstream" else 0.0
    origin = Origin(delay=delay, body_bytes=300_000 if name == "abort_upload" else 2000).start()
    edge = Edge(upstream=origin.address, client_header_timeout=1.0, client_body_timeout=1.0,
                keepalive_timeout=2.0, send_timeout=1.0, proxy_read_timeout=6.0).start()
    try:
        if name == "normal":
            result = run_curl([edge.url("/")])
        elif name == "abort_slow_upstream":
            result = run_curl(["--max-time", "0.2", edge.url("/slow")])
            time.sleep(0.4)
        elif name == "abort_upload":
            # A body curl never finishes sending: the server sees the upload end early.
            result = run_curl(["--max-time", "0.3", "--limit-rate", "20k", "-X", "POST",
                               "--data-binary", "@-", edge.url("/")],
                              data=b"z" * 300_000)
        else:
            raise SystemExit(f"unknown case {name}")
        time.sleep(0.3)
        access = list(edge.access)
        errors = [row["message"] for row in edge.error_log]
    finally:
        edge.stop()
        counts = origin.counts()
        origin.stop()
    return {"curl": result, "statuses": [row["status"] for row in access], "errors": errors,
            "origin": counts}


def main() -> None:
    record = {"curl": CURL, "runs_each": RUNS, "cases": {}}
    for name in ("normal", "empty_reply", "abort_slow_upstream", "abort_upload"):
        runs = [case(name) for _ in range(RUNS)]
        exits = sorted({run["curl"]["exit"] for run in runs})
        record["cases"][name] = {
            "exit_codes": exits,
            "http_codes": sorted({str(run["curl"]["http_code"]) for run in runs}),
            "stderr": sorted({run["curl"]["stderr"] for run in runs if run["curl"]["stderr"]}),
            "statuses": sorted({str(status) for run in runs for status in run["statuses"]}),
            "errors": sorted({message for run in runs for message in run["errors"]}),
            "runs": runs,
        }
        print(f"{name:<20} exit={exits} statuses={record['cases'][name]['statuses']} "
              f"stderr={record['cases'][name]['stderr']}")
    write("03_clients", record)


if __name__ == "__main__":
    main()
