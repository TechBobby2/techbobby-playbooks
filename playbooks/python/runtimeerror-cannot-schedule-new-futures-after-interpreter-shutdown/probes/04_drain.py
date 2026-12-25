"""shutdown(wait, cancel_futures) and queued work x 5 runs.

    python3 probes/04_drain.py    # writes results/04_drain.json
"""
from __future__ import annotations

import json
import statistics

from common import last_json, repeat, run_py, save

CELLS = {
    "wait_true": """import concurrent.futures as cf, json, time
def task(): time.sleep(0.05); return 1
ex = cf.ThreadPoolExecutor(max_workers=1); future = ex.submit(task)
start = time.perf_counter(); ex.shutdown(wait=True); elapsed = (time.perf_counter() - start) * 1000
print(json.dumps({'elapsed_ms': round(elapsed, 1), 'result': future.result(),
                  'done_after': future.done(), 'cancelled': future.cancelled()}))
""",
    "wait_false": """import concurrent.futures as cf, json, time
def task(): time.sleep(0.1); return 1
ex = cf.ThreadPoolExecutor(max_workers=1); future = ex.submit(task)
time.sleep(0.01)
start = time.perf_counter(); ex.shutdown(wait=False); elapsed = (time.perf_counter() - start) * 1000
early = {'elapsed_ms': round(elapsed, 2), 'future_done_now': future.done()}
time.sleep(0.15)
early.update({'result_late': future.result(), 'done_late': future.done()})
print(json.dumps(early))
""",
    "wait_false_queued_all_run": """import concurrent.futures as cf, json, threading
gate = threading.Event()
def task(n): gate.wait(2); return n
ex = cf.ThreadPoolExecutor(max_workers=1)
futures = [ex.submit(task, i) for i in range(4)]
ex.shutdown(wait=False); gate.set()
results = [f.result(timeout=2) for f in futures]
print(json.dumps({'results': results, 'cancelled': sum(1 for f in futures if f.cancelled())}))
""",
    "cancel_futures_wait_false": """import concurrent.futures as cf, json, threading
gate = threading.Event()
def task(n): gate.wait(2); return n
ex = cf.ThreadPoolExecutor(max_workers=1)
futures = [ex.submit(task, i) for i in range(4)]
ex.shutdown(wait=False, cancel_futures=True); gate.set()
out = []
for f in futures:
    try: out.append(('ok', f.result(timeout=2)))
    except Exception as exc: out.append((type(exc).__name__, str(exc)))
print(json.dumps({'results': out, 'cancelled': sum(1 for f in futures if f.cancelled())}))
""",
    "cancel_futures_wait_true": """import concurrent.futures as cf, json, threading, time
gate = threading.Event()
def task(n): gate.wait(2); return n
ex = cf.ThreadPoolExecutor(max_workers=1)
futures = [ex.submit(task, i) for i in range(4)]
threading.Timer(0.03, gate.set).start()
start = time.perf_counter(); ex.shutdown(wait=True, cancel_futures=True); elapsed = (time.perf_counter() - start) * 1000
out = []
for f in futures:
    try: out.append(('ok', f.result(timeout=2)))
    except Exception as exc: out.append((type(exc).__name__, str(exc)))
print(json.dumps({'elapsed_ms': round(elapsed, 1), 'results': out,
                  'cancelled': sum(1 for f in futures if f.cancelled())}))
""",
    "control_queued_all_run": """import concurrent.futures as cf, json, time
def task(n): time.sleep(0.01); return n
ex = cf.ThreadPoolExecutor(max_workers=1)
futures = [ex.submit(task, i) for i in range(4)]
results = [f.result(timeout=2) for f in futures]
ex.shutdown()
print(json.dumps({'results': results, 'cancelled': sum(1 for f in futures if f.cancelled())}))
""",
}


def summarize(name: str, cell: dict) -> dict:
    if isinstance(cell.get("results"), list) and cell["results"] and isinstance(cell["results"][0], list):
        cell["ok_count"] = sum(1 for item in cell["results"] if item[0] == "ok")
        cell["cancelled_count"] = sum(1 for item in cell["results"] if item[0] == "CancelledError")
    elif isinstance(cell.get("results"), list):
        cell["ok_count"] = len(cell["results"])
        cell["cancelled_count"] = sum(1 for item in cell["results"] if item == "CancelledError")
    return cell


def main() -> None:
    cells = {}
    for name, code in CELLS.items():
        if "elapsed_ms" in code:
            samples = []
            for _ in range(5):
                data = last_json(run_py(code, timeout=10)["stdout"]) or {}
                samples.append(data)
            elapsed = [s.pop("elapsed_ms") for s in samples]
            base = json.dumps(samples[0], sort_keys=True)
            cell = dict(samples[0])
            cell.update({"elapsed_samples_ms": elapsed,
                         "elapsed_median_ms": round(statistics.median(elapsed), 2),
                         "elapsed_min_ms": min(elapsed), "elapsed_max_ms": max(elapsed),
                         "runs": 5,
                         "identical_runs": sum(1 for s in samples
                                               if json.dumps(s, sort_keys=True) == base)})
            cells[name] = summarize(name, cell)
            continue
        cell = repeat(lambda code=code, name=name: summarize(
            name, last_json(run_py(code, timeout=10)["stdout"]) or {}))
        cells[name] = cell
    payload = {"meta": {"cells": len(cells), "runs_each": 5, "runs_total": len(cells) * 5},
               "cells": cells}
    save("04_drain.json", payload)
    for name, cell in cells.items():
        detail = {k: v for k, v in cell.items()
                  if k not in {"identical_runs", "runs", "elapsed_samples_ms", "results"}}
        print(f"{name:28} {detail} identical={cell['identical_runs']}/5")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
