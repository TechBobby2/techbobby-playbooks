"""Where executor shutdown failures are printed and what exit code they leave x 5 runs.

    python3 probes/08_diagnostics.py    # writes results/08_diagnostics.json
"""
from __future__ import annotations

from common import last_json, repeat, run_py, save

CELLS = {
    "atexit_uncaught": """import atexit, json
@atexit.register
def boom():
    raise RuntimeError('boom in atexit')
print(json.dumps({'ok': True, 'main': 'done'}))
""",
    "daemon_uncaught": """import json, threading, time
def worker():
    time.sleep(0.1)
    raise RuntimeError('boom in daemon')
threading.Thread(target=worker, daemon=True).start()
time.sleep(0.3)
print(json.dumps({'ok': True, 'main': 'done'}))
""",
    "nondaemon_uncaught": """import json, threading
def worker():
    raise RuntimeError('boom in thread')
t = threading.Thread(target=worker); t.start(); t.join()
print(json.dumps({'ok': True, 'main': 'done'}))
""",
    "main_uncaught_submit": """import concurrent.futures as cf, json
ex = cf.ThreadPoolExecutor(max_workers=1); ex.shutdown()
print(json.dumps({'ok': True, 'main': 'before submit'}))
ex.submit(lambda: 1)
""",
    "worker_exception_retrieved": """import concurrent.futures as cf, json
ex = cf.ThreadPoolExecutor(max_workers=1)
def fail(): raise ValueError('worker boom')
future = ex.submit(fail)
try:
    future.result(timeout=2)
except Exception as exc:
    first = f'{type(exc).__name__}: {exc}'
ex.shutdown()
print(json.dumps({'ok': True, 'retrieved': first}))
""",
    "initializer_failure": """import concurrent.futures as cf, json, time
def bad(): raise ValueError('init boom')
ex = cf.ThreadPoolExecutor(max_workers=1, initializer=bad)
try:
    first = second = ''
    try:
        ex.submit(lambda: 1).result(timeout=2)
    except Exception as exc:
        first = f'{type(exc).__name__}: {exc}'
    time.sleep(0.1)
    try:
        ex.submit(lambda: 2)
    except Exception as exc:
        second = f'{type(exc).__name__}: {exc}'
    ex.shutdown()
    print(json.dumps({'ok': True, 'first': first, 'second': second}))
finally:
    ex.shutdown(wait=True)
""",
    "worker_thread_name": """import concurrent.futures as cf, json, threading
ex = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix='asyncio')
name = ex.submit(lambda: threading.current_thread().name).result()
daemon_name = ex.submit(lambda: str(threading.current_thread().daemon)).result()
ex.shutdown()
print(json.dumps({'ok': True, 'thread_name': name, 'daemon': daemon_name}))
""",
}


def summarize(result: dict) -> dict:
    data = last_json(result["stdout"]) or {}
    stderr = result["stderr"]
    data.update({
        "returncode": result["returncode"],
        "stderr_lines": len([line for line in stderr.splitlines() if line.strip()]),
        "stderr_first": stderr.splitlines()[0] if stderr else "",
        "stderr_last": stderr.splitlines()[-1] if stderr else "",
        "ignored_atexit": stderr.count("Exception ignored in atexit callback"),
        "thread_header": stderr.count("Exception in thread"),
        "initializer_header": stderr.count("Exception in initializer"),
    })
    return data


def main() -> None:
    cells = {}
    for name, code in CELLS.items():
        cells[name] = repeat(lambda code=code: summarize(run_py(code, timeout=10)))
    payload = {"meta": {"cells": len(cells), "runs_each": 5, "runs_total": len(cells) * 5},
               "cells": cells}
    save("08_diagnostics.json", payload)
    for name, cell in cells.items():
        print(f"{name:30} rc={cell['returncode']} lines={cell['stderr_lines']} "
              f"first={cell['stderr_first']!r} last={cell['stderr_last']!r} "
              f"identical={cell['identical_runs']}/5")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
