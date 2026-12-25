"""The executor shutdown messages x 5 runs: explicit, interpreter exit, asyncio, broken pool.

    python3 probes/02_messages.py    # writes results/02_messages.json
"""
from __future__ import annotations

import sys

from common import ROOT, last_json, repeat, run_py, save

SANDBOX = ROOT / "sandbox"
if str(SANDBOX) not in sys.path:
    sys.path.insert(0, str(SANDBOX))
import executorshield  # noqa: E402

TEMPLATE = """import concurrent.futures as cf, asyncio, atexit, json, sys, threading, time, warnings
warnings.simplefilter('ignore')
def report(ok, kind='', message='', where='main'):
    print(json.dumps({'ok': ok, 'type': kind, 'message': message, 'where': where}), flush=True)
try:
BODY
except BaseException as exc:
    report(False, type(exc).__name__, str(exc))
"""

CELLS = {
    "explicit_thread_submit": """
ex = cf.ThreadPoolExecutor(max_workers=1)
ex.submit(lambda: 1).result()
ex.shutdown()
try:
    ex.submit(lambda: 2)
    report(True)
except Exception as exc:
    report(False, type(exc).__name__, str(exc))""",
    "explicit_thread_map": """
ex = cf.ThreadPoolExecutor(max_workers=1)
ex.submit(lambda: 1).result()
ex.shutdown()
try:
    ex.map(lambda x: x, [1, 2])
    report(True)
except Exception as exc:
    report(False, type(exc).__name__, str(exc))""",
    "explicit_thread_wait_false": """
ex = cf.ThreadPoolExecutor(max_workers=1)
ex.submit(lambda: 1).result()
ex.shutdown(wait=False)
try:
    ex.submit(lambda: 2)
    report(True)
except Exception as exc:
    report(False, type(exc).__name__, str(exc))""",
    "explicit_thread_after_with": """
with cf.ThreadPoolExecutor(max_workers=1) as ex:
    ex.submit(lambda: 1).result()
try:
    ex.submit(lambda: 2)
    report(True)
except Exception as exc:
    report(False, type(exc).__name__, str(exc))""",
    "explicit_thread_double_shutdown": """
ex = cf.ThreadPoolExecutor(max_workers=1)
ex.shutdown(); ex.shutdown()
try:
    ex.submit(lambda: 2)
    report(True)
except Exception as exc:
    report(False, type(exc).__name__, str(exc))""",
    "explicit_process_submit": """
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
    "interpreter_atexit_new_executor": """
from concurrent.futures import ThreadPoolExecutor
def late():
    try:
        pool = ThreadPoolExecutor(max_workers=1)
        pool.submit(lambda: 1)
        report(True, where='atexit')
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit')
atexit.register(late)
print('registered', flush=True)""",
    "interpreter_atexit_lazy_import": """
def late():
    try:
        pool = cf.ThreadPoolExecutor(max_workers=1)
        pool.submit(lambda: 1)
        report(True, where='atexit')
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'atexit')
atexit.register(late)
print('registered', flush=True)""",
    "interpreter_daemon_submit": """
ex = cf.ThreadPoolExecutor(max_workers=1)
def daemon():
    time.sleep(0.25)
    try:
        ex.submit(lambda: 9)
        report(True, where='daemon')
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'daemon')
threading.Thread(target=daemon, daemon=True).start()
ex.submit(time.sleep, 0.6)""",
    "interpreter_daemon_new_pool": """
def daemon():
    time.sleep(0.25)
    try:
        pool = cf.ThreadPoolExecutor(max_workers=1)
        pool.submit(lambda: 9)
        report(True, where='daemon')
    except Exception as exc:
        report(False, type(exc).__name__, str(exc), 'daemon')
threading.Thread(target=daemon, daemon=True).start()
warm = cf.ThreadPoolExecutor(max_workers=1)
warm.submit(time.sleep, 0.6)""",
    "asyncio_run_in_executor": """
async def main():
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, lambda: 1)
    await loop.shutdown_default_executor()
    try:
        loop.run_in_executor(None, lambda: 2); report(True)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc))
asyncio.run(main())""",
    "asyncio_to_thread": """
async def main():
    loop = asyncio.get_running_loop()
    await asyncio.to_thread(lambda: 1)
    await loop.shutdown_default_executor()
    try:
        await asyncio.to_thread(lambda: 2); report(True)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc))
asyncio.run(main())""",
    "loop_closed_run_in_executor": """
loop = asyncio.new_event_loop(); loop.close()
try:
    loop.run_in_executor(None, lambda: 2); report(True)
except Exception as exc:
    report(False, type(exc).__name__, str(exc))""",
    "broken_initializer": """
def bad():
    raise ValueError('init boom')
ex = cf.ThreadPoolExecutor(max_workers=1, initializer=bad)
try:
    try:
        ex.submit(lambda: 1).result(timeout=2)
        report(True)
    except Exception as exc:
        report(False, type(exc).__name__, str(exc))
finally:
    ex.shutdown(wait=True)""",
}


def summarize(result: dict) -> dict:
    data = last_json(result["stdout"]) or {}
    data.update({"returncode": result["returncode"],
                 "stderr_lines": len([line for line in result["stderr"].splitlines() if line.strip()]),
                 "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else ""})
    data["kind"] = executorshield.classify(data.get("message", "")) if not data.get("ok") else "no-error"
    return data


def main() -> None:
    cells = {}
    for name, body in CELLS.items():
        indented = "\n".join("    " + line if line.strip() else line
                             for line in body.strip("\n").splitlines())
        code = TEMPLATE.replace("BODY", indented)
        cells[name] = repeat(lambda code=code: summarize(run_py(code, timeout=10)))
    payload = {"meta": {"cells": len(cells), "runs_each": 5, "runs_total": len(cells) * 5},
               "cells": cells}
    save("02_messages.json", payload)
    for name, cell in cells.items():
        print(f"{name:36} rc={cell['returncode']} {cell.get('type', '')}: "
              f"{cell.get('message', '')[:58]} [{cell['kind']}] "
              f"identical={cell['identical_runs']}/5")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
