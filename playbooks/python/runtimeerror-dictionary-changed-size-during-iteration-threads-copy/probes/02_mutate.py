#!/usr/bin/env python3
"""Experiment A: six containers x five mutations during iteration, five fresh interpreters each."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_mutate.json"
DRIVER = ROOT / "sandbox" / "mutate_driver.py"
RUNS = 5
CONTAINERS = ["dict", "defaultdict", "OrderedDict", "set", "list", "deque"]
MUTATIONS = ["add", "delete", "setvalue", "swap", "pop_last"]


def run_once(container: str, mutation: str, seed: str = "0") -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    if seed is None:
        env.pop("PYTHONHASHSEED", None)
    else:
        env["PYTHONHASHSEED"] = seed
    done = subprocess.run([sys.executable, str(DRIVER), container, mutation],
                          capture_output=True, text=True, timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{container}/{mutation}: exit {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cells: dict[str, dict] = {}
    for container in CONTAINERS:
        cells[container] = {}
        for mutation in MUTATIONS:
            if container == "set" and mutation == "setvalue":
                cells[container][mutation] = {
                    "container": container, "mutation": mutation, "outcome": "not-applicable",
                    "message": "", "visits": 0, "initial_len": 5, "final_len": 5,
                    "final": "", "capped": False, "identical_runs": RUNS,
                }
                continue
            runs = [run_once(container, mutation) for _ in range(RUNS)]
            keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
            first = dict(runs[0])
            first["identical_runs"] = keys.count(keys[0])
            cells[container][mutation] = first

    errors = [(c, m) for c in CONTAINERS for m in MUTATIONS
              if cells[c][m]["outcome"] == "RuntimeError"]
    returned = [(c, m) for c in CONTAINERS for m in MUTATIONS
                if cells[c][m]["outcome"] == "returned"]
    messages: dict[str, int] = {}
    for c, m in errors:
        message = cells[c][m]["message"]
        messages[message] = messages.get(message, 0) + 1
    summary = {
        "containers": len(CONTAINERS), "mutations": len(MUTATIONS),
        "cells": len(CONTAINERS) * len(MUTATIONS),
        "runs_each": RUNS,
        "total_runs": len(CONTAINERS) * len(MUTATIONS) * RUNS,
        "runtime_errors": len(errors),
        "returned": len(returned),
        "not_applicable": len(CONTAINERS) * len(MUTATIONS) - len(errors) - len(returned),
        "identical_all": sum(1 for c in CONTAINERS for m in MUTATIONS
                             if cells[c][m]["identical_runs"] == RUNS),
        "size_message": sum(1 for c, m in errors
                            if cells[c][m]["message"] == "dictionary changed size during iteration"),
        "keys_message": sum(1 for c, m in errors
                            if cells[c][m]["message"] == "dictionary keys changed during iteration"),
        "capped": sum(1 for c in CONTAINERS for m in MUTATIONS if cells[c][m]["capped"]),
        "silent_with_extra_visits": sum(
            1 for c, m in returned if cells[c][m]["visits"] != cells[c][m]["initial_len"]),
        "messages": messages,
    }
    unpinned = {}
    for mutation in ("swap", "delete", "pop_last"):
        rows = [run_once("set", mutation, seed=None) for _ in range(RUNS)]
        unpinned[mutation] = {"visits": [row["visits"] for row in rows],
                              "outcomes": [row["outcome"] for row in rows],
                              "final_lens": [row["final_len"] for row in rows]}
    unpinned_out = {
        m: {"visits_min": min(v["visits"]), "visits_max": max(v["visits"]),
            "visits": v["visits"], "outcomes": v["outcomes"], "runs": len(v["visits"])}
        for m, v in unpinned.items()
    }
    record = {
        "meta": {"python": platform.python_version(), "runs_each": RUNS,
                 "max_visits": 100, "total_runs": summary["total_runs"],
                 "hash_seed": "0"},
        "order": CONTAINERS, "mutations": MUTATIONS, "cells": cells, "summary": summary,
        "unpinned_set": unpinned_out,
    }
    (ROOT / "results" / "02_mutate_unpinned.json").write_text(
        json.dumps(unpinned_out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for container in CONTAINERS:
        for mutation in MUTATIONS:
            row = cells[container][mutation]
            print(f"{container:12} {mutation:9} -> {row['outcome']:16} visits={row['visits']:3} "
                  f"final_len={row['final_len']:3} {row['message'][:44]:44} "
                  f"identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
