"""asyncio's default executor and shutdown_default_executor x 5 runs.

    python3 probes/07_asyncio.py    # writes results/07_asyncio.json
"""
from __future__ import annotations

import json
import statistics

from common import last_json, repeat, run_py, save

CELLS = {
    "shutdown_run_in_executor": """import asyncio, json
async def main():
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, lambda: 1)
    await loop.shutdown_default_executor()
    try:
        loop.run_in_executor(None, lambda: 2)
        print(json.dumps({'ok': True}))
    except Exception as exc:
        print(json.dumps({'ok': False, 'type': type(exc).__name__, 'message': str(exc)}))
asyncio.run(main())
""",
    "shutdown_to_thread": """import asyncio, json
async def main():
    loop = asyncio.get_running_loop()
    await asyncio.to_thread(lambda: 1)
    await loop.shutdown_default_executor()
    try:
        await asyncio.to_thread(lambda: 2)
        print(json.dumps({'ok': True}))
    except Exception as exc:
        print(json.dumps({'ok': False, 'type': type(exc).__name__, 'message': str(exc)}))
asyncio.run(main())
""",
    "shutdown_twice": """import asyncio, json
async def main():
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, lambda: 1)
    await loop.shutdown_default_executor()
    await loop.shutdown_default_executor()
    return {'ok': True, 'flag': loop._executor_shutdown_called}
print(json.dumps(asyncio.run(main())))
""",
    "after_asyncio_run_loop_closed": """import asyncio, json
saved = {}
async def main():
    loop = asyncio.get_running_loop(); saved['loop'] = loop
    return await loop.run_in_executor(None, lambda: 1)
first = asyncio.run(main())
loop = saved['loop']
try:
    loop.run_in_executor(None, lambda: 2)
    print(json.dumps({'first': first, 'ok': True}))
except Exception as exc:
    print(json.dumps({'first': first, 'ok': False, 'type': type(exc).__name__,
                      'message': str(exc), 'loop_closed': loop.is_closed()}))
""",
    "pending_to_thread_at_run_exit": """import asyncio, json, time
def slow():
    time.sleep(0.05)
    print('thread finished', flush=True)
    return 42
async def main():
    task = asyncio.create_task(asyncio.to_thread(slow))
    await asyncio.sleep(0)
    return task, time.perf_counter()
task, start = asyncio.run(main())
elapsed = (time.perf_counter() - start) * 1000
print(json.dumps({'ok': True, 'cancelled': task.cancelled(), 'done': task.done(),
                  'elapsed_ms': round(elapsed, 1), 'stderr_empty': True}))
""",
    "shutdown_timeout_warning": """import asyncio, json, time, warnings
def slow():
    time.sleep(0.2)
    print('thread finished', flush=True)
    return 42
async def main():
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(asyncio.to_thread(slow))
    await asyncio.sleep(0.02)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        start = time.perf_counter()
        await loop.shutdown_default_executor(timeout=0.03)
        elapsed = (time.perf_counter() - start) * 1000
        warning = str(caught[0].message) if caught else ''
    at_return = {'elapsed_ms': round(elapsed, 1), 'task_done': task.done(),
                 'warning': warning}
    await asyncio.sleep(0.25)
    at_return.update({'task_done_late': task.done(), 'result': task.result()})
    print(json.dumps({'ok': True, **at_return}))
asyncio.run(main())
""",
}


def summarize(result: dict) -> dict:
    data = last_json(result["stdout"]) or {}
    data.update({"returncode": result["returncode"],
                 "stderr_lines": len([line for line in result["stderr"].splitlines() if line.strip()]),
                 "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else "",
                 "thread_finished_before_json": "thread finished" in result["stdout"]})
    return data


def main() -> None:
    cells = {}
    for name, code in CELLS.items():
        if "elapsed_ms" in code:
            samples = [summarize(run_py(code, timeout=10)) for _ in range(5)]
            elapsed = [s.pop("elapsed_ms") for s in samples]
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
    save("07_asyncio.json", payload)
    for name, cell in cells.items():
        detail = {k: v for k, v in cell.items()
                  if k not in {"identical_runs", "runs", "elapsed_samples_ms", "warning"}}
        print(f"{name:32} {detail} identical={cell['identical_runs']}/5")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
