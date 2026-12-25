"""Interpreter-exit ordering: atexit hooks, daemon and non-daemon threads x 5 runs.

    python3 probes/05_interpreter.py    # writes results/05_interpreter.json
"""
from __future__ import annotations

import json
import statistics

from common import last_json, repeat, run_py, save

TEMPLATE = """import concurrent.futures as cf, atexit, json, sys, threading, time, warnings
warnings.simplefilter('ignore')
def report(ok, kind='', message='', where='main', **extra):
    payload = {'ok': ok, 'type': kind, 'message': message, 'where': where,
               'self_shutdown': extra.get('self_shutdown'), 'is_finalizing': sys.is_finalizing()}
    print(json.dumps(payload), flush=True)
try:
BODY
except BaseException as exc:
    report(False, type(exc).__name__, str(exc))
"""

CELLS = {
    "atexit_used_executor": """
ex = cf.ThreadPoolExecutor(max_workers=1)
ex.submit(lambda: 1).result()
def late():
    self_shutdown = ex._shutdown
    try:
        ex.submit(lambda: 7); report(True, where='atexit', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit', self_shutdown=self_shutdown)
atexit.register(late)""",
    "atexit_unused_executor": """
ex = cf.ThreadPoolExecutor(max_workers=1)
def late():
    self_shutdown = ex._shutdown
    try:
        ex.submit(lambda: 7); report(True, where='atexit', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit', self_shutdown=self_shutdown)
atexit.register(late)""",
    "atexit_new_executor_imported": """
from concurrent.futures import ThreadPoolExecutor
def late():
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        pool.submit(lambda: 7); report(True, where='atexit', self_shutdown=False)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit', self_shutdown=False)
atexit.register(late)""",
    "atexit_new_executor_lazy": """
def late():
    try:
        pool = cf.ThreadPoolExecutor(max_workers=1)
        pool.submit(lambda: 7); report(True, where='atexit')
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit')
atexit.register(late)""",
    "daemon_submit_used_executor": """
ex = cf.ThreadPoolExecutor(max_workers=1)
def daemon():
    time.sleep(0.25)
    self_shutdown = ex._shutdown
    try:
        ex.submit(lambda: 9); report(True, where='daemon', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'daemon', self_shutdown=self_shutdown)
threading.Thread(target=daemon, daemon=True).start()
ex.submit(time.sleep, 0.6)""",
    "daemon_new_pool": """
warm = cf.ThreadPoolExecutor(max_workers=1)
def daemon():
    time.sleep(0.25)
    try:
        pool = cf.ThreadPoolExecutor(max_workers=1)
        pool.submit(lambda: 9); report(True, where='daemon')
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'daemon')
threading.Thread(target=daemon, daemon=True).start()
warm.submit(time.sleep, 0.6)""",
    "daemon_submit_unused_executor": """
ex = cf.ThreadPoolExecutor(max_workers=1)
warm = cf.ThreadPoolExecutor(max_workers=1)
def daemon():
    time.sleep(0.25)
    self_shutdown = ex._shutdown
    try:
        ex.submit(lambda: 9); report(True, where='daemon', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'daemon', self_shutdown=self_shutdown)
threading.Thread(target=daemon, daemon=True).start()
warm.submit(time.sleep, 0.6)""",
    "non_daemon_thread_waited": """
def worker():
    time.sleep(0.08)
    print(json.dumps({'ok': True, 'type': '', 'message': 'worker finished', 'where': 'thread',
                      'self_shutdown': None, 'is_finalizing': False}), flush=True)
t = threading.Thread(target=worker)
t.start()
start = time.perf_counter()
def late():
    print(json.dumps({'ok': True, 'type': '', 'message': 'exit callback', 'where': 'atexit',
                      'self_shutdown': None, 'is_finalizing': sys.is_finalizing(),
                      'wr_elapsed_ms': round((time.perf_counter() - start) * 1000, 1)}), flush=True)
atexit.register(late)""",
    "non_daemon_submit_after_main": """
ex = cf.ThreadPoolExecutor(max_workers=1)
ex.submit(lambda: 1).result()
def worker():
    time.sleep(0.25)
    self_shutdown = ex._shutdown
    try:
        ex.submit(lambda: 7); report(True, where='thread', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'thread', self_shutdown=self_shutdown)
threading.Thread(target=worker).start()""",
    "non_daemon_submit_unused_executor": """
ex = cf.ThreadPoolExecutor(max_workers=1)
def worker():
    time.sleep(0.25)
    self_shutdown = ex._shutdown
    try:
        ex.submit(lambda: 7); report(True, where='thread', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'thread', self_shutdown=self_shutdown)
threading.Thread(target=worker).start()""",
    "non_daemon_submit_busy_executor": """
ex = cf.ThreadPoolExecutor(max_workers=1)
ex.submit(time.sleep, 0.6)
def worker():
    time.sleep(0.25)
    self_shutdown = ex._shutdown
    try:
        ex.submit(lambda: 7); report(True, where='thread', self_shutdown=self_shutdown)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'thread', self_shutdown=self_shutdown)
threading.Thread(target=worker).start()""",
    "non_daemon_thread_joined": """
ex = cf.ThreadPoolExecutor(max_workers=1)
def worker():
    time.sleep(0.05)
    self_shutdown = ex._shutdown
    try:
        future = ex.submit(lambda: 7)
        print(json.dumps({'ok': True, 'type': '', 'message': 'future submitted', 'where': 'thread',
                          'self_shutdown': self_shutdown, 'is_finalizing': sys.is_finalizing(),
                          'value': future.result()}), flush=True)
    except Exception as exc:
        print(json.dumps({'ok': False, 'type': type(exc).__name__, 'message': str(exc),
                          'where': 'thread', 'self_shutdown': self_shutdown,
                          'is_finalizing': sys.is_finalizing()}), flush=True)
owner = threading.Thread(target=worker)
owner.start()
owner.join()
ex.shutdown(wait=True)""",
}


def summarize(result: dict) -> dict:
    data = last_json(result["stdout"]) or {}
    data.update({
        "returncode": result["returncode"],
        "stderr_lines": len([line for line in result["stderr"].splitlines() if line.strip()]),
        "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else "",
        "stdout_lines": len([line for line in result["stdout"].splitlines() if line.strip()]),
    })
    return data


def main() -> None:
    cells = {}
    for name, body in CELLS.items():
        indented = "\n".join("    " + line if line.strip() else line
                             for line in body.strip("\n").splitlines())
        code = TEMPLATE.replace("BODY", indented)
        if name == "non_daemon_thread_waited":
            samples = []
            for _ in range(5):
                data = summarize(run_py(code, timeout=10))
                samples.append(data)
            elapsed = [s.pop("wr_elapsed_ms", None) for s in samples]
            base = json.dumps(samples[0], sort_keys=True)
            cell = dict(samples[0])
            cell.update({"elapsed_samples_ms": elapsed,
                         "elapsed_median_ms": round(statistics.median(elapsed), 1),
                         "elapsed_min_ms": min(elapsed), "elapsed_max_ms": max(elapsed),
                         "runs": 5,
                         "identical_runs": sum(1 for s in samples
                                               if json.dumps(s, sort_keys=True) == base)})
            cells[name] = cell
            continue
        cells[name] = repeat(lambda code=code: summarize(run_py(code, timeout=10)))
    payload = {"meta": {"cells": len(cells), "runs_each": 5, "runs_total": len(cells) * 5},
               "cells": cells}
    save("05_interpreter.json", payload)
    for name, cell in cells.items():
        print(f"{name:32} rc={cell['returncode']} {cell.get('where')} "
              f"{cell.get('type', '')}: {cell.get('message', '')[:48]} "
              f"self_shutdown={cell.get('self_shutdown')} finalizing={cell.get('is_finalizing')} "
              f"elapsed={cell.get('elapsed_median_ms')} identical={cell['identical_runs']}/5")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
