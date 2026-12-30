#!/usr/bin/env python3
"""dictloop.py: function checks run five times each, plus a two-writer snapshot stress run."""
from __future__ import annotations

import collections
import json
import pathlib
import platform
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "06_module.json"
sys.path.insert(0, str(ROOT / "sandbox"))
import dictloop  # noqa: E402

RUNS = 5


def checks() -> dict[str, bool]:
    out = {}
    d = {"a": 1, "b": 2, "c": 3}
    out["keys_is_a_list_copy"] = dictloop.keys(d) == ["a", "b", "c"]
    out["items_is_a_list_of_pairs"] = dictloop.items(d) == [("a", 1), ("b", 2), ("c", 3)]

    m = {"a": 1, "b": 2, "c": 3}
    removed = dictloop.drop_where(m, lambda k, v: v % 2 == 1)
    out["drop_where_removes_matching"] = m == {"b": 2}
    out["drop_where_returns_removed_in_order"] = removed == ["a", "c"]
    out["drop_where_empty_returns_empty"] = dictloop.drop_where({}, lambda k, v: True) == []
    m = {"a": 1, "b": 2}
    dictloop.drop_where(m, lambda k, v: True)
    out["drop_where_can_empty_the_dict"] = m == {}

    m = {"a": 1, "b": 2, "c": 3}
    changed = dictloop.rewrite_where(m, lambda k, v: v > 1, lambda k, v: v * 10)
    out["rewrite_where_changes_values"] = m == {"a": 1, "b": 20, "c": 30}
    out["rewrite_where_counts_changes"] = changed == 2
    out["rewrite_where_keeps_size"] = len(m) == 3

    dd = collections.defaultdict(int, {"x": 1, "y": 2})
    out["drop_where_accepts_defaultdict"] = dictloop.drop_where(dd, lambda k, v: v == 1) == ["x"]

    m = {"a": 1, "b": 2, "c": 3}
    pairs = dictloop.pop_all(m)
    out["pop_all_is_lifo"] = pairs == [("c", 3), ("b", 2), ("a", 1)]
    out["pop_all_empties_the_dict"] = m == {}

    locked = dictloop.LockedDict({"a": 1})
    locked.set("b", 2)
    out["locked_set_len"] = (len(locked), locked.get("b")) == (2, 2)
    out["locked_get_default"] = locked.get("missing", "none") == "none"
    locked.delete("a")
    out["locked_delete"] = locked.keys() == ["b"]
    snap = locked.snapshot()
    snap["c"] = 3
    out["locked_snapshot_is_independent"] = locked.keys() == ["b"]
    try:
        locked.delete("missing")
        out["locked_missing_raises_keyerror"] = False
    except KeyError:
        out["locked_missing_raises_keyerror"] = True

    step = dictloop.LockedDict({"a": 1, "b": 2})
    out["locked_swap_returns_old_value"] = step.swap("a", "c", 3) == 1
    out["locked_swap_keeps_the_key_count"] = (len(step), step.keys()) == (2, ["b", "c"])
    try:
        step.swap("missing", "d", 4)
        out["locked_swap_missing_raises_keyerror"] = False
    except KeyError:
        out["locked_swap_missing_raises_keyerror"] = True
    out["locked_swap_missing_inserts_nothing"] = step.keys() == ["b", "c"]

    batch = dictloop.LockedDict({"x": 1, "y": 2})

    def drop_x_add_z(data: dict) -> int:
        data.pop("x")
        data["z"] = 3
        return sum(data.values())

    out["locked_mutate_returns_the_result"] = batch.mutate(drop_x_add_z) == 5
    out["locked_mutate_applies_the_batch"] = batch.keys() == ["y", "z"]

    shared = dictloop.LockedDict()
    errors = []
    done = threading.Event()

    def writer(prefix: str) -> None:
        try:
            for i in range(1000):
                shared.set(f"{prefix}{i}", i)
                if i % 10 == 0:
                    time.sleep(0.0002)
        except Exception as exc:                       # noqa: BLE001 - recorded
            errors.append(repr(exc))

    reader_sizes = []

    def reader() -> None:
        try:
            while not done.is_set():
                reader_sizes.append(len(shared.snapshot()))
            reader_sizes.append(len(shared.snapshot()))
        except Exception as exc:                       # noqa: BLE001 - recorded
            errors.append(repr(exc))

    writers = [threading.Thread(target=writer, args=("a",)),
               threading.Thread(target=writer, args=("b",))]
    reader_thread = threading.Thread(target=reader)
    reader_thread.start()
    for thread in writers:
        thread.start()
    for thread in writers:
        thread.join(timeout=30)
    done.set()
    reader_thread.join(timeout=30)
    out["locked_stress_no_error"] = not errors
    out["locked_stress_final_len"] = len(shared) == 2000
    out["locked_stress_reader_sizes_valid"] = (
        bool(reader_sizes) and min(reader_sizes) >= 0 and max(reader_sizes) <= 2000
        and all(a <= b for a, b in zip(reader_sizes, reader_sizes[1:])))
    out["stress_reader_min"] = min(reader_sizes)
    out["stress_reader_max"] = max(reader_sizes)
    out["stress_reader_snapshots"] = len(reader_sizes)
    return out


def main() -> None:
    first = checks()
    identical = {name: 1 for name in first}
    snapshot_counts = [int(first["stress_reader_snapshots"])]
    reader_mins = [int(first["stress_reader_min"])]
    reader_maxs = [int(first["stress_reader_max"])]
    for _ in range(RUNS - 1):
        again = checks()
        snapshot_counts.append(int(again["stress_reader_snapshots"]))
        reader_mins.append(int(again["stress_reader_min"]))
        reader_maxs.append(int(again["stress_reader_max"]))
        for name, value in again.items():
            if value == first[name]:
                identical[name] += 1
    checks_record = {name: {"ok": first[name], "identical_runs": identical[name]}
                     for name in first if name not in ("stress_reader_min", "stress_reader_max",
                                                       "stress_reader_snapshots")}  # noqa: E501
    summary = {
        "checks": len(checks_record),
        "checks_ok": sum(1 for row in checks_record.values() if row["ok"]),
        "checks_identical": sum(1 for row in checks_record.values() if row["identical_runs"] == RUNS),
        "runs_each": RUNS,
        "stress_writers": 2,
        "stress_writes_each": 1000,
        "stress_final_len": 2000,
        "stress_snapshots": int(first["stress_reader_snapshots"]),
        "stress_snapshots_5": snapshot_counts,
        "stress_reader_min": int(min(reader_mins)),
        "stress_reader_max": int(max(reader_maxs)),
        "stress_reader_min_5": reader_mins,
        "stress_reader_max_5": reader_maxs,
    }
    record = {"meta": {"python": platform.python_version(), "runs_each": RUNS},
              "checks": checks_record, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for name, row in checks_record.items():
        print(f"  {'ok ' if row['ok'] else 'FAIL'} {name} ({row['identical_runs']}/{RUNS})")


if __name__ == "__main__":
    main()
