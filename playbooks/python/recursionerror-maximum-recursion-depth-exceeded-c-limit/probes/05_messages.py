"""The RecursionError message variants: which limit fired is written in the suffix.

    python3 probes/05_messages.py    # writes results/05_messages.json
"""
from __future__ import annotations

import json
import re

from common import last_json, run_py, save

WRAP = """import json, sys

def failure_depth(exc):
    tb = exc.__traceback__
    if tb is None:
        return None
    depth, frame = 0, tb.tb_frame.f_back
    while tb is not None:
        depth, tb = depth + 1, tb.tb_next
    while frame is not None:
        depth, frame = depth + 1, frame.f_back
    return depth
{setup}
try:
{body}
    out = {{"ok": True}}
except Exception as exc:
    out = {{"ok": False, "type": type(exc).__name__, "message": str(exc),
           "failure_depth": failure_depth(exc), "limit": sys.getrecursionlimit()}}
print(json.dumps(out))
"""

CELLS = {
    "python_call": (
        "recursion in a function, default limit",
        "",
        "    def probe(n=0):\n        return probe(n + 1)\n    probe()"),
    "repr_list_9997": (
        "repr() of a list nested 9997 deep",
        "",
        "    a = []\n    for _ in range(9997):\n        a = [a]\n    RESULT = repr(a)"),
    "str_class_high_limit": (
        "str() on a class whose __str__ calls str(self), limit 1,000,000",
        "sys.setrecursionlimit(1000000)\nclass A:\n    def __str__(self):\n        return str(self)",
        "    RESULT = str(A())"),
    "json_decode_array": (
        "json.loads() of 9998 nested arrays",
        "",
        "    s = '[' * 9998 + ']' * 9998\n    RESULT = json.loads(s)"),
    "json_decode_object": (
        "json.loads() of 9998 nested objects",
        "",
        "    s = '{\"a\":' * 9998 + '1' + '}' * 9998\n    RESULT = json.loads(s)"),
    "json_encode_list": (
        "json.dumps() of a list nested 9997 deep",
        "",
        "    a = []\n    for _ in range(9997):\n        a = [a]\n    RESULT = json.dumps(a)"),
    "pickle_dumps_list": (
        "pickle.dumps() of a list nested 4999 deep",
        "import pickle",
        "    a = []\n    for _ in range(4999):\n        a = [a]\n    RESULT = pickle.dumps(a)"),
    "deepcopy_list": (
        "copy.deepcopy() of a list nested 499 deep, default limit",
        "import copy",
        "    a = []\n    for _ in range(499):\n        a = [a]\n    RESULT = copy.deepcopy(a)"),
    "setlimit_too_low": (
        "sys.setrecursionlimit(1) at module depth 1",
        "",
        "    sys.setrecursionlimit(1)"),
    "compare_default": (
        "a class whose __lt__ compares self with the other object, default limit 1,000",
        "class A:\n    def __lt__(self, other):\n        return self < other",
        "    RESULT = A() < A()"),
    "compare_high": (
        "a class whose __lt__ compares self with the other object, limit 1,000,000",
        "sys.setrecursionlimit(1000000)\nclass A:\n    def __lt__(self, other):\n        return self < other",
        "    RESULT = A() < A()"),
    "getattr_high": (
        "a class whose __getattr__ calls getattr(self, name), limit 1,000,000",
        "sys.setrecursionlimit(1000000)\nclass B:\n    def __getattr__(self, name):\n        return getattr(self, name)",
        "    RESULT = B().x"),
    "compare_list_high": (
        "a == b for two lists nested 9998 deep",
        "",
        "    a = []\n    b = []\n    for _ in range(9998):\n        a = [a]\n        b = [b]\n"
        "    RESULT = (a == b)"),
    "isinstance_meta_high": (
        "isinstance() on a metaclass whose __instancecheck__ calls isinstance(), limit 1,000,000",
        "sys.setrecursionlimit(1000000)\nclass M(type):\n"
        "    def __instancecheck__(cls, inst):\n        return isinstance(inst, cls)\n"
        "class C(metaclass=M):\n    pass",
        "    RESULT = isinstance(1, C)"),
    "call_object_high": (
        "a __call__ that calls self inside list(map(...)), limit 1,000,000",
        "sys.setrecursionlimit(1000000)\nclass A:\n    def __call__(self):\n        return self()",
        "    RESULT = list(map(lambda _: A()(), [0]))"),
}

DEL_CODE = """import json, sys
sys.setrecursionlimit(200)
class A:
    def __del__(self):
        self.__del__()
a = A()
del a
print(json.dumps({"parent_finished": True}))
"""

THREAD_CODE = """import json, threading
def probe(n=0):
    return probe(n + 1)
def worker():
    probe()
t = threading.Thread(target=worker, name="probe")
t.start(); t.join()
print(json.dumps({"parent_finished": True}))
"""


def normalize(text: str) -> str:
    text = re.sub(r"0x[0-9a-fA-F]+", "0xADDR", text)
    return text


def cell_code(setup: str, body: str) -> str:
    return WRAP.format(setup=setup, body=body)


def main() -> None:
    cells = {}
    for key, (label, setup, body) in CELLS.items():
        code = cell_code(setup, body)
        runs = []
        for _ in range(5):
            result = run_py(code)
            data = last_json(result["stdout"]) or {"ok": None, "type": "NO_OUTPUT",
                                                  "message": result["stderr"][-200:]}
            data["returncode"] = result["returncode"]
            data["stderr"] = normalize(result["stderr"])
            runs.append(data)
        base = json.dumps(runs[0], sort_keys=True, ensure_ascii=False)
        cells[key] = {
            "label": label, "ok": runs[0].get("ok"), "type": runs[0].get("type"),
            "message": runs[0].get("message"), "returncode": runs[0]["returncode"],
            "identical_runs": sum(1 for r in runs
                                  if json.dumps(r, sort_keys=True, ensure_ascii=False) == base),
            "runs": 5,
        }
        if "failure_depth" in runs[0]:
            cells[key]["failure_depth"] = runs[0]["failure_depth"]
            cells[key]["limit"] = runs[0]["limit"]
        print(f"{key:24} {cells[key]['type']}: {cells[key]['message']} "
              f"depth={cells[key].get('failure_depth')} limit={cells[key].get('limit')} "
              f"({cells[key]['identical_runs']}/5)")

    ignored_runs = []
    for _ in range(5):
        result = run_py(DEL_CODE)
        stdout = last_json(result["stdout"]) or {}
        stderr = normalize(result["stderr"])
        ignored_runs.append({
            "parent_finished": stdout.get("parent_finished"),
            "returncode": result["returncode"],
            "exception_ignored": "Exception ignored in" in stderr,
            "has_recursion_message": "RecursionError: maximum recursion depth exceeded" in stderr,
            "repeated_line": next((line.strip() for line in stderr.splitlines()
                                   if "Previous line repeated" in line), ""),
            "stderr_last": stderr.splitlines()[-1] if stderr else "",
        })
    base = json.dumps(ignored_runs[0], sort_keys=True)
    cells["del_ignored"] = dict(ignored_runs[0])
    cells["del_ignored"].update({
        "label": "__del__ recursing, limit 200",
        "identical_runs": sum(1 for r in ignored_runs
                              if json.dumps(r, sort_keys=True) == base), "runs": 5})
    print("del_ignored:", cells["del_ignored"])

    thread_runs = []
    for _ in range(5):
        result = run_py(THREAD_CODE)
        stdout = last_json(result["stdout"]) or {}
        stderr = normalize(result["stderr"])
        thread_runs.append({
            "parent_finished": stdout.get("parent_finished"),
            "returncode": result["returncode"],
            "stderr_first": stderr.splitlines()[0] if stderr else "",
            "has_recursion_message": "RecursionError: maximum recursion depth exceeded" in stderr,
            "repeated_line": next((line.strip() for line in stderr.splitlines()
                                   if "Previous line repeated" in line), ""),
        })
    base = json.dumps(thread_runs[0], sort_keys=True)
    cells["thread_uncaught"] = dict(thread_runs[0])
    cells["thread_uncaught"].update({
        "label": "uncaught RecursionError inside a thread", "type": "RecursionError",
        "message": "maximum recursion depth exceeded",
        "identical_runs": sum(1 for r in thread_runs
                              if json.dumps(r, sort_keys=True) == base), "runs": 5})
    print("thread_uncaught:", cells["thread_uncaught"])

    payload = {"meta": {"cells": len(cells), "runs_each": 5,
                        "runs_total": len(cells) * 5},
               "cells": cells}
    save("05_messages.json", payload)
    print("saved 05_messages.json")


if __name__ == "__main__":
    main()
