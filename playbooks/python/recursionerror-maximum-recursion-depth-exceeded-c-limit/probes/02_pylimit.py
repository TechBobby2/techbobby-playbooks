"""How the Python recursion limit translates into frames: limits x 5 runs, plus the edges.

    python3 probes/02_pylimit.py    # reads nothing, writes results/02_pylimit.json
"""
from __future__ import annotations

from common import last_json, repeat, run_py, save

DEPTH_CODE = """import json, sys
LIMIT = {limit}
if LIMIT:
    sys.setrecursionlimit(LIMIT)
def probe(n=0):
    try:
        return probe(n + 1)
    except RecursionError as exc:
        return n, str(exc)
deepest, message = probe()
print(json.dumps({{"limit": sys.getrecursionlimit(), "deepest": deepest,
                  "message": message}}))
"""

THREAD_DEFAULT = """import json, sys, threading
out = {}
def probe(n=0):
    try:
        return probe(n + 1)
    except RecursionError as exc:
        return n, str(exc)
def worker():
    out["result"] = probe()
    out["thread_limit"] = sys.getrecursionlimit()
t = threading.Thread(target=worker)
t.start(); t.join()
print(json.dumps({"limit": sys.getrecursionlimit(), "thread_limit": out["thread_limit"],
                  "deepest": out["result"][0], "message": out["result"][1]}))
"""

THREAD_AT_DEPTH = """import json, sys, threading
out = {}
def probe(n=0):
    try:
        return probe(n + 1)
    except RecursionError as exc:
        return n, str(exc)
def worker():
    out["result"] = probe()
    out["thread_limit"] = sys.getrecursionlimit()
def deep(n):
    if n == 0:
        t = threading.Thread(target=worker)
        t.start(); t.join()
        return
    deep(n - 1)
deep(900)
print(json.dumps({"limit": sys.getrecursionlimit(), "thread_limit": out["thread_limit"],
                  "deepest": out["result"][0], "message": out["result"][1],
                  "main_depth_at_thread": 900}))
"""

EDGE_CODE = """import json, sys
out = {{}}
try:
    {statement}
    out["ok"] = True
    out["limit"] = sys.getrecursionlimit()
except Exception as exc:
    out["ok"] = False
    out["type"] = type(exc).__name__
    out["message"] = str(exc)
print(json.dumps(out))
"""

BELOW_DEPTH_CODE = """import json, sys
out = {}
def f(n):
    if n == 0:
        try:
            sys.setrecursionlimit(30)
            out["ok"] = True
        except Exception as exc:
            out["ok"] = False
            out["type"] = type(exc).__name__
            out["message"] = str(exc)
        return
    f(n - 1)
f(50)
print(json.dumps(out))
"""


def depth_cell(limit: int | None) -> dict:
    result = run_py(DEPTH_CODE.format(limit=limit or 0))
    data = last_json(result["stdout"]) or {}
    return {"requested_limit": limit or 0, "limit": data.get("limit"),
            "deepest": data.get("deepest"), "message": data.get("message"),
            "returncode": result["returncode"]}


def main() -> None:
    cells = {}
    for limit in (None, 10, 50, 200, 2000, 5000, 10000, 100000, 1000000):
        key = "default" if limit is None else f"limit_{limit}"
        cells[key] = repeat(lambda limit=limit: depth_cell(limit))
    for key, code, extra in (("thread_default", THREAD_DEFAULT, {}),
                             ("thread_at_main_900", THREAD_AT_DEPTH,
                              {"main_depth_at_thread": 900})):
        def run_thread_cell(code=code, extra=extra):
            result = run_py(code)
            data = last_json(result["stdout"]) or {}
            data.update(extra)
            data["returncode"] = result["returncode"]
            return data
        cells[key] = repeat(run_thread_cell)

    edges = {}
    for key, statement in (
            ("set_limit_0", "sys.setrecursionlimit(0)"),
            ("set_limit_neg1", "sys.setrecursionlimit(-1)"),
            ("set_limit_1", "sys.setrecursionlimit(1)"),
            ("set_limit_huge", "sys.setrecursionlimit(10 ** 9)"),
            ("set_limit_at_3000", "sys.setrecursionlimit(3000)")):
        def run_edge(statement=statement):
            result = run_py(EDGE_CODE.format(statement=statement))
            data = last_json(result["stdout"]) or {}
            data["returncode"] = result["returncode"]
            return data
        edges[key] = repeat(run_edge)

    def below_depth():
        result = run_py(BELOW_DEPTH_CODE)
        data = last_json(result["stdout"]) or {}
        data["returncode"] = result["returncode"]
        data["depth_at_call"] = 52
        return data
    edges["set_limit_below_depth"] = repeat(below_depth)

    deepest = {key: cells[key]["deepest"] for key in cells if cells[key].get("deepest") is not None}
    payload = {"meta": {"cells": len(cells), "edge_cells": len(edges), "runs_each": 5,
                        "runs_total": (len(cells) + len(edges)) * 5},
               "cells": cells, "edges": edges,
               "observed_limits": sorted({cell["limit"] for cell in cells.values()
                                          if cell.get("limit") is not None}),
               "deepest_by_limit": deepest}
    save("02_pylimit.json", payload)
    for key, cell in cells.items():
        print(f"{key:20} limit={cell['limit']:<8} deepest={cell['deepest']:<8} "
              f"identical={cell['identical_runs']}/5  {cell['message']}")
    for key, cell in edges.items():
        print(f"{key:24} ok={cell.get('ok')} {cell.get('type', '')} {cell.get('message', '')}")
    print("total runs:", payload["meta"]["runs_total"])


if __name__ == "__main__":
    main()
