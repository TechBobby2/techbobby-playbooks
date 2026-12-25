"""Ten call paths after an explicit executor shutdown x 5 runs.

    python3 probes/03_explicit.py    # writes results/03_explicit.json
"""
from __future__ import annotations

from common import last_json, repeat, run_py, save

TEMPLATE = """import concurrent.futures as cf, json, threading, time
out = {}
try:
BODY
except BaseException as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})
print(json.dumps(out))
"""

CELLS = {
    "submit_after_shutdown": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.submit(lambda: 1).result(); ex.shutdown()
out['self_shutdown'] = ex._shutdown
try:
    ex.submit(lambda: 2); out.update({'ok': True})
except Exception as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})""",
    "map_after_shutdown": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.submit(lambda: 1).result(); ex.shutdown()
try:
    ex.map(lambda x: x, [1, 2]); out.update({'ok': True})
except Exception as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})""",
    "submit_after_wait_false": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.submit(lambda: 1).result(); ex.shutdown(wait=False)
try:
    ex.submit(lambda: 2); out.update({'ok': True})
except Exception as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})""",
    "submit_after_context_exit": """
with cf.ThreadPoolExecutor(max_workers=1) as ex:
    ex.submit(lambda: 1).result()
try:
    ex.submit(lambda: 2); out.update({'ok': True})
except Exception as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})""",
    "submit_after_double_shutdown": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.shutdown(); ex.shutdown()
try:
    ex.submit(lambda: 2); out.update({'ok': True})
except Exception as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})""",
    "submit_after_cancel_futures": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.submit(lambda: 1).result(); ex.shutdown(cancel_futures=True)
try:
    ex.submit(lambda: 2); out.update({'ok': True})
except Exception as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})""",
    "submit_from_other_thread": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.submit(lambda: 1).result(); ex.shutdown()
seen = {}
def worker():
    try:
        ex.submit(lambda: 2); seen['ok'] = True
    except Exception as exc:
        seen.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})
t = threading.Thread(target=worker); t.start(); t.join()
out.update(seen)""",
    "shutdown_twice_returns": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.shutdown(); ex.shutdown()
out.update({'ok': True})""",
    "submit_before_shutdown_control": """
ex = cf.ThreadPoolExecutor(max_workers=1)
out['value'] = ex.submit(lambda: 7).result()
ex.shutdown()
out.update({'ok': True})""",
    "map_after_shutdown_iterate": """
ex = cf.ThreadPoolExecutor(max_workers=1); ex.shutdown()
try:
    iterator = ex.map(lambda x: x, [1, 2])
    out['map_returned'] = type(iterator).__name__
    out['values'] = list(iterator); out.update({'ok': True})
except Exception as exc:
    out.update({'ok': False, 'type': type(exc).__name__, 'message': str(exc)})""",
}


def main() -> None:
    cells = {}
    for name, body in CELLS.items():
        indented = "\n".join("    " + line if line.strip() else line
                             for line in body.strip("\n").splitlines())
        code = TEMPLATE.replace("BODY", indented)
        cells[name] = repeat(lambda code=code: last_json(run_py(code, timeout=10)["stdout"]) or {})
    payload = {"meta": {"cells": len(cells), "runs_each": 5, "runs_total": len(cells) * 5},
               "cells": cells}
    save("03_explicit.json", payload)
    for name, cell in cells.items():
        print(f"{name:34} ok={cell.get('ok')} {cell.get('type', '')}: "
              f"{cell.get('message', '')[:55]} value={cell.get('value', cell.get('values'))} "
              f"identical={cell['identical_runs']}/5")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
