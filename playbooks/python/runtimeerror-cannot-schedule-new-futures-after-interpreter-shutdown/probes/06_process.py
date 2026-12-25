"""ProcessPoolExecutor shutdown paths x 5 runs, cancel race x 30 runs.

    python3 probes/06_process.py    # writes results/06_process.json
"""
from __future__ import annotations

import collections

from common import last_json, repeat, run_py, save

CANCEL_RUNS = 30

TEMPLATE = """import concurrent.futures as cf, atexit, json, sys, threading, time
def report(ok, kind='', message='', where='main', **extra):
    print(json.dumps({'ok': ok, 'type': kind, 'message': message, 'where': where,
                      'self_shutdown': extra.get('self_shutdown')}), flush=True)
try:
BODY
except BaseException as exc:
    report(False, type(exc).__name__, str(exc))
"""

CELLS = {
    "explicit_shutdown_submit": """
ex = cf.ProcessPoolExecutor(max_workers=1)
try:
    ex.submit(abs, -1).result()
    ex.shutdown()
    try:
        ex.submit(abs, -2); report(True)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc))
finally:
    ex.shutdown(wait=True)""",
    "context_exit_submit": """
with cf.ProcessPoolExecutor(max_workers=1) as ex:
    ex.submit(abs, -1).result()
try:
    ex.submit(abs, -2); report(True)
except Exception as exc:
    report(False, type(exc).__name__, str(exc))""",
    "atexit_unused_executor": """
ex = cf.ProcessPoolExecutor(max_workers=1)
def late():
    self_shutdown = ex._shutdown_thread
    try:
        ex.submit(abs, -7); report(True, where='atexit', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit', self_shutdown=self_shutdown)
atexit.register(late)""",
    "atexit_used_executor": """
ex = cf.ProcessPoolExecutor(max_workers=1)
ex.submit(abs, -1).result()
def late():
    self_shutdown = ex._shutdown_thread
    try:
        ex.submit(abs, -7); report(True, where='atexit', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit', self_shutdown=self_shutdown)
atexit.register(late)""",
    "daemon_race_used_executor": """
ex = cf.ProcessPoolExecutor(max_workers=1)
def daemon():
    time.sleep(0.3)
    self_shutdown = ex._shutdown_thread
    try:
        ex.submit(abs, -9); report(True, where='daemon', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'daemon', self_shutdown=self_shutdown)
threading.Thread(target=daemon, daemon=True).start()
ex.submit(time.sleep, 0.8)""",
    "broken_process_pool": """
import os
def crash():
    os._exit(1)
ex = cf.ProcessPoolExecutor(max_workers=1)
future = ex.submit(crash)
try:
    future.result(timeout=5); report(True)
except Exception as exc:
    first = f'{type(exc).__name__}: {exc}'
    try:
        ex.submit(abs, -1); second = 'no-error'
    except Exception as exc2:
        second = f'{type(exc2).__name__}: {exc2}'
    print(json.dumps({'ok': False, 'type': type(exc).__name__, 'message': first,
                      'first_error': first, 'second_error': second, 'where': 'broken'}),
          flush=True)
finally:
    ex.shutdown(wait=True)""",
    "cancel_futures_immediate": """
import time as clock
def slow(n):
    clock.sleep(0.05)
    return n
ex = cf.ProcessPoolExecutor(max_workers=1)
futures = [ex.submit(slow, i) for i in range(4)]
ex.shutdown(wait=True, cancel_futures=True)
ran = 0; cancelled = 0
for future in futures:
    try:
        future.result(timeout=5); ran += 1
    except Exception as exc:
        if type(exc).__name__ == 'CancelledError':
            cancelled += 1
print(json.dumps({'ok': True, 'ran': ran, 'cancelled': cancelled, 'submitted': 4,
                  'where': 'cancel'}), flush=True)""",
}


def summarize(name: str, result: dict) -> dict:
    data = last_json(result["stdout"]) or {}
    data.update({"returncode": result["returncode"],
                 "stderr_lines": len([line for line in result["stderr"].splitlines() if line.strip()]),
                 "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else ""})
    return data


def main() -> None:
    cells = {}
    for name, body in CELLS.items():
        indented = "\n".join("    " + line if line.strip() else line
                             for line in body.strip("\n").splitlines())
        code = TEMPLATE.replace("BODY", indented)
        if name == "cancel_futures_immediate":
            samples = [summarize(name, run_py(code, timeout=20)) for _ in range(CANCEL_RUNS)]
            ran = [sample["ran"] for sample in samples]
            cancelled = [sample["cancelled"] for sample in samples]
            ran_counts = collections.Counter(ran)
            cancelled_counts = collections.Counter(cancelled)
            cells[name] = {
                "ok": True, "returncode": 0, "submitted": 4,
                "ran_samples": ran, "cancelled_samples": cancelled,
                "ran_min": min(ran), "ran_max": max(ran),
                "cancelled_min": min(cancelled), "cancelled_max": max(cancelled),
                "ran_distribution": {str(value): ran_counts[value]
                                     for value in sorted(ran_counts)},
                "cancelled_distribution": {str(value): cancelled_counts[value]
                                           for value in sorted(cancelled_counts)},
                "ran_mode": ran_counts.most_common(1)[0][0],
                "cancelled_mode": cancelled_counts.most_common(1)[0][0],
                "runs": CANCEL_RUNS,
                "identical_runs": ran_counts.most_common(1)[0][1],
            }
            continue
        cells[name] = repeat(lambda code=code, name=name: summarize(name, run_py(code, timeout=20)))
    runs_total = (len(cells) - 1) * 5 + CANCEL_RUNS
    payload = {"meta": {"cells": len(cells), "runs_each": 5, "cancel_runs": CANCEL_RUNS,
                        "runs_total": runs_total},
               "cells": cells}
    save("06_process.json", payload)
    for name, cell in cells.items():
        print(f"{name:32} rc={cell.get('returncode')} {cell.get('where')} "
              f"{cell.get('type', '')}: {cell.get('message', '')[:58]} "
              f"self={cell.get('self_shutdown')} ran={cell.get('ran_samples', cell.get('ran'))} "
              f"identical={cell['identical_runs']}/{cell.get('runs', 5)}")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
