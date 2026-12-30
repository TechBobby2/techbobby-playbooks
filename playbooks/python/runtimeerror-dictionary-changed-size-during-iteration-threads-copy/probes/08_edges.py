#!/usr/bin/env python3
"""dictloop.py edge cases: each run five times in a fresh child interpreter and compared."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "08_edges.json"
DRIVER = ROOT / "sandbox" / "edge_driver.py"
RUNS = 5

ORDER = [
    "empty_container", "empty_locked", "nested_snapshot", "defaultdict_read",
    "defaultdict_mutate", "ordereddict_order", "userdict_order", "mapping_proxy",
    "predicate_raises", "rewrite_identity", "rewrite_mixed", "rewrite_adds_key",
    "locked_falsy_mapping", "locked_defaults", "locked_snapshot_shape",
    "locked_from_collections", "keys_items_fresh_lists",
]

EXPECTED = {
    "empty_container": {
        "after": {}, "drop": [], "items": [], "keys": [], "pop": [], "rewrite": 0,
    },
    "empty_locked": {
        "bool": False, "get_default": "fallback", "get_missing": None, "keys": [], "len": 0,
        "snapshot": {},
    },
    "nested_snapshot": {
        "key_list": ["a", "b"], "new_key_in_snapshot": False,
        "pair_list": [["a", {"x": 99}], ["b", {"y": 2}]], "shallow_shared": True,
        "snapshot_len": 2,
    },
    "defaultdict_read": {
        "factory_is_list": True, "keys": ["a", "b"], "len_after_reads": 2,
        "missing_not_inserted": True, "pairs": [["a", [1]], ["b", [2]]],
    },
    "defaultdict_mutate": {
        "changed": 1, "factory_is_int": True, "items": [["y", 2], ["z", 30]],
        "removed": ["x"],
    },
    "ordereddict_order": {
        "after_rewrite": [["a", 11], ["c", 3]], "changed": 1,
        "drained": [["c", 3], ["a", 11]], "keys": ["b", "a", "c"], "left": [],
        "removed": ["b"],
    },
    "userdict_order": {
        "after_rewrite": [["b", 2], ["c", 30]], "changed": 1,
        "drained": [["b", 2], ["c", 30]], "items": [["a", 1], ["b", 2], ["c", 3]],
        "keys": ["a", "b", "c"], "left": [], "removed": ["a"],
    },
    "mapping_proxy": {
        "drop_error": "TypeError: 'mappingproxy' object does not support item deletion",
        "items": [["a", 1], ["b", 2]], "keys": ["a", "b"],
        "rewrite_error": "TypeError: 'mappingproxy' object does not support item assignment",
    },
    "predicate_raises": {
        "after": {"a": 1, "b": 2, "c": 3}, "error": "ValueError: boom",
    },
    "rewrite_identity": {
        "after": {"a": 1, "b": 2}, "changed": 0, "same_values": True,
    },
    "rewrite_mixed": {
        "after": {"a": 2, "b": 2, "c": 3}, "changed": 1,
    },
    "rewrite_adds_key": {
        "after": {"a": 2, "b": 3, "new_a": 1, "new_b": 2}, "changed": 2, "error": "none",
        "keys": ["a", "b", "new_a", "new_b"],
    },
    "locked_falsy_mapping": {
        "get_a": 1, "len": 2, "mapping_len": 2, "mapping_truthy": False,
        "snapshot": {"a": 1, "b": 2},
    },
    "locked_defaults": {
        "b": 5, "get_missing_default": "fallback", "get_missing_none": None,
        "get_none_value": None, "len_after_set_delete": 1,
        "missing_delete": "KeyError: 'missing'",
    },
    "locked_snapshot_shape": {
        "nested_is_shared": True, "nested_shared": [1, 9], "snapshot_keys": ["a", "b", "c"],
        "snapshot_type": "dict", "store_keys": ["a", "b"], "store_type": "list",
    },
    "locked_from_collections": {
        "dd_snapshot": {"x": 1}, "dd_type": "dict", "od_snapshot": {"x": 1, "y": 2},
        "od_type": "dict",
    },
    "keys_items_fresh_lists": {
        "dict_keys_after": ["a", "b"], "keys_type": "list", "pair_types": ["tuple"],
        "pairs_type": "list", "returned_keys": ["a", "b", "c"],
    },
}


def run_once(case: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True, text=True,
                          timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{case}: driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cases = {}
    for case in ORDER:
        runs = [run_once(case) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["ok"] = first == EXPECTED[case]
        first["identical_runs"] = keys.count(keys[0])
        cases[case] = first
    summary = {
        "cases": len(ORDER),
        "ok": sum(1 for case in ORDER if cases[case]["ok"]),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for case in ORDER if cases[case]["identical_runs"] == RUNS),
    }
    record = {"meta": {"runs_each": RUNS, "python": platform.python_version()},
              "order": ORDER, "cases": cases, "expected": EXPECTED, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in ORDER:
        print(f"{case:24} ok={cases[case]['ok']} identical={cases[case]['identical_runs']}/{RUNS}")
        if not cases[case]["ok"]:
            print("   got     ", json.dumps({k: v for k, v in cases[case].items()
                                             if k not in ("identical_runs", "ok")},
                                            sort_keys=True, ensure_ascii=False))
            print("   expected", json.dumps(EXPECTED[case], sort_keys=True, ensure_ascii=False))
    if summary["ok"] != len(ORDER):
        raise SystemExit("edge case results do not match the expected values")
    if summary["identical_all"] != len(ORDER):
        raise SystemExit("an edge case did not give the same result in every run")


if __name__ == "__main__":
    main()
