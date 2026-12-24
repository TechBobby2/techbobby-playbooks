"""The fixed C-call limit: where repr, json, pickle and deepcopy stop, with and without a raised
Python limit.

    python3 probes/03_climit.py    # writes results/03_climit.json
"""
from __future__ import annotations

import json

from common import last_json, run_py, save

OP_BUILDERS = {
    "repr_list": ("nested list, repr()",
                  "a=[]\nfor _ in range(DEPTH): a=[a]\nRESULT = repr(a)"),
    "str_list": ("nested list, str()",
                 "a=[]\nfor _ in range(DEPTH): a=[a]\nRESULT = str(a)"),
    "json_decode_array": ("json.loads nested arrays",
                          "s='['*DEPTH+']'*DEPTH\nRESULT = json.loads(s)"),
    "json_decode_object": ("json.loads nested objects",
                           "s='{\"a\":'*DEPTH + '1' + '}'*DEPTH\nRESULT = json.loads(s)"),
    "json_encode_list": ("json.dumps nested list", None),
    "pickle_dumps_list": ("pickle.dumps nested list", None),
    "deepcopy_list": ("copy.deepcopy nested list", None),
    "deepcopy_list_limit_10000": ("copy.deepcopy nested list, limit 10000", None),
}

RUNNER = """import copy, json, pickle, sys
LIMIT = {limit}
if LIMIT:
    sys.setrecursionlimit(LIMIT)
DEPTH = {depth}
try:
{body}
    out = {{"ok": True, "length": len(RESULT)}}
except Exception as exc:
    out = {{"ok": False, "type": type(exc).__name__, "message": str(exc)}}
print(json.dumps(out))
"""

NESTED = "a=[]\nfor _ in range(DEPTH): a=[a]"
BODIES = {
    "repr_list": NESTED + "\nRESULT = repr(a)",
    "str_list": NESTED + "\nRESULT = str(a)",
    "json_decode_array": "s='['*DEPTH+']'*DEPTH\nRESULT = json.loads(s)",
    "json_decode_object": "s='{\"a\":'*DEPTH + '1' + '}'*DEPTH\nRESULT = json.loads(s)",
    "json_encode_list": NESTED + "\nRESULT = json.dumps(a)",
    "pickle_dumps_list": NESTED + "\nRESULT = pickle.dumps(a)",
    "deepcopy_list": NESTED + "\nRESULT = copy.deepcopy(a)",
    "deepcopy_list_limit_10000": NESTED + "\nRESULT = copy.deepcopy(a)",
}
LIMITS = {"deepcopy_list_limit_10000": 10000}


def run_op(op: str, depth: int) -> dict:
    body = "\n".join("    " + line for line in BODIES[op].splitlines())
    code = RUNNER.format(limit=LIMITS.get(op, 0), depth=depth, body=body)
    result = run_py(code)
    data = last_json(result["stdout"]) or {"ok": None, "type": "NO_OUTPUT",
                                          "message": result["stderr"][-180:]}
    data["returncode"] = result["returncode"]
    return data


def signature(record: dict) -> str:
    return json.dumps({k: v for k, v in record.items() if k != "length"},
                      sort_keys=True, ensure_ascii=False)


def boundary(op: str) -> tuple[int, int, dict, dict]:
    lo, hi = 1, 20000
    if not run_op(op, lo)["ok"] or run_op(op, hi)["ok"]:
        raise SystemExit(f"{op}: no RecursionError boundary found between 1 and 20000")
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if run_op(op, mid)["ok"]:
            lo = mid
        else:
            hi = mid
    return lo, hi, run_op(op, lo), run_op(op, hi)


def main() -> None:
    cells = {}
    for op in OP_BUILDERS:
        lo, hi, ok_rec, fail_rec = boundary(op)
        ok_runs = [run_op(op, lo) for _ in range(5)]
        fail_runs = [run_op(op, hi) for _ in range(5)]
        cells[op] = {
            "label": OP_BUILDERS[op][0],
            "python_limit": LIMITS.get(op, 1000),
            "last_ok_depth": lo,
            "first_fail_depth": hi,
            "ok_identical_runs": sum(1 for r in ok_runs if signature(r) == signature(ok_rec)),
            "fail_identical_runs": sum(1 for r in fail_runs if signature(r) == signature(fail_rec)),
            "ok_record": ok_rec,
            "fail_record": fail_rec,
            "runs_each": 5,
        }
        print(f"{op:28} ok<={lo:<6} fail>={hi:<6} {fail_rec.get('type')}: "
              f"{fail_rec.get('message')}  identical {cells[op]['ok_identical_runs']}/5, "
              f"{cells[op]['fail_identical_runs']}/5")

    # Control: raising the Python limit to 1,000,000 does not move the repr boundary.
    control = {}
    for depth, ok_expected in ((9996, True), (9997, False)):
        runs = []
        for _ in range(5):
            body = "\n".join("    " + line for line in BODIES["repr_list"].splitlines())
            code = RUNNER.format(limit=1000000, depth=depth, body=body)
            result = run_py(code)
            data = last_json(result["stdout"]) or {}
            runs.append(data)
        control[f"repr_at_{depth}_limit_1e6"] = {
            "depth": depth, "ok": runs[0].get("ok"), "message": runs[0].get("message"),
            "identical_runs": sum(1 for r in runs if signature(r) == signature(runs[0])),
        }
        print(f"control limit=1e6 depth={depth}: ok={runs[0].get('ok')} "
              f"{runs[0].get('message')} identical {control[f'repr_at_{depth}_limit_1e6']['identical_runs']}/5")

    payload = {
        "meta": {"cells": len(cells), "runs_each": 5,
                 "boundary_runs": len(cells) * 2 * 5, "control_cells": len(control),
                 "highest_boundary": max(c["first_fail_depth"] for c in cells.values()),
                 "lowest_boundary": min(c["first_fail_depth"] for c in cells.values())},
        "cells": cells, "control": control,
    }
    save("03_climit.json", payload)
    print("saved 03_climit.json")


if __name__ == "__main__":
    main()
