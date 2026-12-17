#!/usr/bin/env python3
"""143 in detail: SIGTERM with no handler, with handlers that exit 0 or 143, and ignored."""
from __future__ import annotations

import os
import pathlib
import signal
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sigprobe  # noqa: E402

RUNS = 5

CHILDREN = {
    "default": {
        "label": "No handler (default action: terminate)",
        "code": ("import sys; sys.stdout.write('READY\\n'); sys.stdout.flush(); "
                 "sys.stdin.read()"),
    },
    "handler_exit0": {
        "label": "Handler calls sys.exit(0)",
        "code": ("import signal, sys; "
                 "signal.signal(signal.SIGTERM, lambda *a: sys.exit(0)); "
                 "sys.stdout.write('READY\\n'); sys.stdout.flush(); sys.stdin.read()"),
    },
    "handler_exit143": {
        "label": "Handler calls sys.exit(143)",
        "code": ("import signal, sys; "
                 "signal.signal(signal.SIGTERM, lambda *a: sys.exit(143)); "
                 "sys.stdout.write('READY\\n'); sys.stdout.flush(); sys.stdin.read()"),
    },
    "handler_cleanup": {
        "label": "Handler sleeps 50 ms, then sys.exit(0)",
        "code": ("import signal, sys, time\n"
                 "def stop(signum, frame):\n"
                 "    time.sleep(0.05)\n"
                 "    sys.exit(0)\n"
                 "signal.signal(signal.SIGTERM, stop)\n"
                 "sys.stdout.write('READY\\n'); sys.stdout.flush(); sys.stdin.read()"),
    },
    "ignored": {
        "label": "SIGTERM ignored; parent sends SIGKILL 200 ms later",
        "code": ("import signal, sys; "
                 "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                 "sys.stdout.write('READY\\n'); sys.stdout.flush(); sys.stdin.read()"),
    },
}


def run_case(name: str, code: str) -> dict:
    child = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    line = child.stdout.readline().strip() if child.stdout else ""
    if line != "READY":
        child.kill()
        child.wait()
        return {"ready": False}
    sent = time.perf_counter()
    os.kill(child.pid, signal.SIGTERM)
    survived_term = None
    if name == "ignored":
        time.sleep(0.2)
        survived_term = child.poll() is None
        if child.poll() is None:
            os.kill(child.pid, signal.SIGKILL)
    returncode = child.wait(timeout=10)
    reaped = time.perf_counter()
    stderr = child.stderr.read().strip() if child.stderr else ""
    child.stdin.close()
    return {"ready": True, "returncode": returncode, "survived_term": survived_term,
            "signal_to_reap_ms": round((reaped - sent) * 1000, 3),
            "stderr_lines": len(stderr.splitlines()), "stderr": stderr[:120]}


def main() -> None:
    record = {"runs_each": RUNS, "cases": {}}
    for name, case in CHILDREN.items():
        runs = [run_case(name, case["code"]) for _ in range(RUNS)]
        codes = sorted({r.get("returncode") for r in runs})
        times = sigprobe.summary([r["signal_to_reap_ms"] for r in runs if r.get("ready")])
        record["cases"][name] = {
            "label": case["label"], "code": case["code"], "runs": runs,
            "returncodes": codes, "signal_to_reap_ms": times,
            "all_survived_term": (all(r["survived_term"] for r in runs)
                                  if name == "ignored" else None),
            "stderr_lines": runs[0].get("stderr_lines"),
        }
        print(f"{name:18} rc={codes} ms={times}")
    sigprobe.write("04_term.json", record)


if __name__ == "__main__":
    main()
