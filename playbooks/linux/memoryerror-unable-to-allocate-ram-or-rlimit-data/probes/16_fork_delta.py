"""Boundary cells forked from a pytest process read higher than from a clean child.

    python3 probes/16_fork_delta.py    # writes results/16_fork_delta.json

test_live runs the boundary cells inside pytest. probe04 forks the calling process, so the
pytest interpreter's own address space shows up in VmRSS, VmData and VmSize. This probe
starts five children that import pytest first, fork the same cells and compares the numbers
with the clean-child records of 04_boundary.json.
"""
from __future__ import annotations

import json
import subprocess
import sys

from common import HERE, save

CHILD = r"""
import importlib.util
import json
import pathlib
import sys

sys.path.insert(0, sys.argv[1])
import pytest  # noqa: F401 - the point: a pytest interpreter as the parent

spec = importlib.util.spec_from_file_location("probe04",
                                              pathlib.Path(sys.argv[1]) / "04_boundary.py")
probe04 = importlib.util.module_from_spec(spec)
sys.modules["probe04"] = probe04
spec.loader.exec_module(probe04)

NAMES = ["host_zeros_1gib", "rss_64m_bytearray_512m_touched"]
by_name = dict(probe04.CELLS)
out = {}
for name in NAMES:
    result = probe04.run_isolated(lambda fn=by_name[name]: probe04._attempt(fn))
    row = result.get("result", result)
    out[name] = {"outcome": row.get("outcome"),
                 "vmrss_mib": row.get("moment_vmrss_mib"),
                 "vmdata_mib": row.get("moment_vmdata_mib"),
                 "vmsize_mib": row.get("moment_vmsize_mib")}
print(json.dumps(out))
"""

NAMES = ("host_zeros_1gib", "rss_64m_bytearray_512m_touched")
REPEATS = 5


def main() -> None:
    clean = json.loads((HERE.parent / "results" / "04_boundary.json").read_text(
        encoding="utf-8"))["cells"]
    runs = []
    for _ in range(REPEATS):
        done = subprocess.run([sys.executable, "-c", CHILD, str(HERE)], capture_output=True,
                              text=True, timeout=180)
        lines = [line for line in done.stdout.splitlines() if line.strip()]
        if not lines:
            raise SystemExit(f"child produced no output: {done.stderr[-400:]}")
        runs.append(json.loads(lines[-1]))
    cells = {}
    for name in NAMES:
        first = runs[0][name]
        cells[name] = {
            "runs": REPEATS,
            "pytest": first,
            "pytest_runs": [row[name] for row in runs],
            "clean": {key: clean[name].get(key) for key in
                      ("outcome", "moment_vmrss_mib", "moment_vmdata_mib", "moment_vmsize_mib")},
            "delta_vmrss_mib": first["vmrss_mib"] - clean[name]["moment_vmrss_mib"],
            "delta_vmdata_mib": first["vmdata_mib"] - clean[name]["moment_vmdata_mib"],
            "delta_vmsize_mib": first["vmsize_mib"] - clean[name]["moment_vmsize_mib"],
        }
        print(name, "pytest", first, "clean",
              {key: clean[name].get(key) for key in ("moment_vmrss_mib", "moment_vmdata_mib")},
              "delta rss/data", cells[name]["delta_vmrss_mib"], cells[name]["delta_vmdata_mib"])
    save("16_fork_delta.json", {"meta": {"cells": len(NAMES), "runs_each": REPEATS},
                                "cells": cells})


if __name__ == "__main__":
    main()
