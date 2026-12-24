"""Why the ulimit -s 512 main-thread boundary moves between runs.

The kernel shifts the initial stack pointer at exec by a random offset below 8,192 bytes
(arch_align_stack() in fs/exec.c / fs/binfmt_elf.c, arch/x86/kernel/process.c), and the stack
limit is counted from the top of the stack mapping, so the usable stack below the first frame
varies by up to ~8 KiB (about 42 levels at 192 bytes) from run to run. The environment strings
sit in the same gap and shift it by their own size.

    python3 probes/15_ulimit_jitter.py    # writes results/15_ulimit_jitter.json
"""
from __future__ import annotations

import hashlib
import json
import os

from common import ROOT, run_py, save

GAP_CODE = """import json
DEPTH = {depth}
sp = int(open("/proc/self/stat").read().split()[27])
hi = int([line for line in open("/proc/self/maps").read().splitlines()
          if "[stack]" in line][0].split()[0].split("-")[1], 16)
environ_bytes = len(open("/proc/self/environ", "rb").read())
print(json.dumps({{"gap": hi - sp, "environ_bytes": environ_bytes}}), flush=True)
a = []
for _ in range(DEPTH):
    a = [a]
try:
    length = len(repr(a))
    print(json.dumps({{"ok": True, "length": length}}), flush=True)
except RecursionError:
    print(json.dumps({{"ok": False}}), flush=True)
"""

BAND_DEPTHS = list(range(2660, 2713, 2))
BAND_RUNS = 20
GAP_DEPTHS = [2670, 2680, 2690, 2700]
GAP_RUNS = 20
ENV_RUNS = 60


def run(depth: int, env: dict | None = None) -> dict:
    result = run_py(GAP_CODE.format(depth=depth), stack_kb=512, env=env)
    rows = {}
    for line in result["stdout"].splitlines():
        if line.startswith("{"):
            rows.update(json.loads(line))
    outcome = "signal" if result["signal"] else ("ok" if rows.get("ok") else "recursion-error")
    rows.update({"depth": depth, "outcome": outcome, "returncode": result["returncode"],
                 "signal": result["signal"], "shell_code": result["shell_code"]})
    return rows


def band(env: dict | None = None) -> dict:
    curve = []
    for depth in BAND_DEPTHS:
        oks = sum(1 for _ in range(BAND_RUNS) if run(depth, env)["outcome"] == "ok")
        curve.append({"depth": depth, "ok": oks, "runs": BAND_RUNS})
    all_ok = [row["depth"] for row in curve if row["ok"] == row["runs"]]
    none_ok = [row["depth"] for row in curve if row["ok"] == 0]
    any_ok = [row["depth"] for row in curve if row["ok"] > 0]
    any_crash = [row["depth"] for row in curve if row["ok"] < row["runs"]]
    mixed = [row["depth"] for row in curve if 0 < row["ok"] < row["runs"]]
    return {
        "depths": len(curve), "runs_per_depth": BAND_RUNS, "runs": len(curve) * BAND_RUNS,
        "all_ok_max": max(all_ok) if all_ok else None,
        "always_crash_min": min(none_ok) if none_ok else None,
        "any_ok_max": max(any_ok) if any_ok else None,
        "any_crash_min": min(any_crash) if any_crash else None,
        "mixed_levels": len(mixed), "curve": curve,
    }


def gaps(env: dict | None = None, runs: int = ENV_RUNS) -> dict:
    rows = []
    for _ in range(runs):
        rows.append(run(2670, env))
    measured = [r for r in rows if "gap" in r]
    gap_values = [r["gap"] for r in measured]
    return {
        "runs": runs, "measured": len(measured),
        "environ_bytes": measured[0]["environ_bytes"] if measured else None,
        "gap_min": min(gap_values) if gap_values else None,
        "gap_max": max(gap_values) if gap_values else None,
        "gap_range": (max(gap_values) - min(gap_values)) if gap_values else None,
    }


def kernel_reference() -> dict:
    folder = ROOT / "sources" / "linux"
    files = {
        "process.c": {"url": "https://raw.githubusercontent.com/torvalds/linux/v6.12/"
                             "arch/x86/kernel/process.c", "lines": [1001, 1006]},
        "binfmt_elf.c": {"url": "https://raw.githubusercontent.com/torvalds/linux/v6.12/"
                                "fs/binfmt_elf.c", "lines": [184, 184]},
        "exec.c": {"url": "https://raw.githubusercontent.com/torvalds/linux/v6.12/fs/exec.c",
                   "lines": [753, 754]},
    }
    record = {}
    for name, meta in files.items():
        path = folder / name
        lines = path.read_text(encoding="utf-8").splitlines()
        start, end = meta["lines"]
        record[name] = {"url": meta["url"], "line_start": start, "line_end": end,
                        "lines": [line.rstrip() for line in lines[start - 1:end]],
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    return record


def main() -> None:
    base = dict(os.environ)
    padded = dict(base)
    padded["PAD"] = "x" * 4096
    small = {"PATH": "/usr/local/bin:/usr/bin:/bin"}

    base_band = band(base)
    print("base band:", {k: v for k, v in base_band.items() if k != "curve"})

    gap_base = gaps(base)
    gap_padded = gaps(padded)
    print("gap base:", gap_base)
    print("gap padded:", gap_padded)

    gap_rows = []
    for depth in GAP_DEPTHS:
        for _ in range(GAP_RUNS):
            row = run(depth, base)
            gap_rows.append({"depth": depth, "gap": row.get("gap"),
                             "environ_bytes": row.get("environ_bytes"),
                             "outcome": row["outcome"]})
    ok_budgets = [r["gap"] + 192 * r["depth"] for r in gap_rows
                  if r["outcome"] == "ok" and r["gap"] is not None]
    crash_budgets = [r["gap"] + 192 * r["depth"] for r in gap_rows
                     if r["outcome"] == "signal" and r["gap"] is not None]
    any_crash_budget_min = min(r["gap"] + 192 * r["depth"] for r in gap_rows
                               if r["outcome"] != "ok" and r["gap"] is not None)
    gap_ok_max = max(ok_budgets) if ok_budgets else None
    budget = {
        "runs": len(gap_rows), "runs_per_depth": GAP_RUNS, "depths": GAP_DEPTHS,
        "ok_runs": len(ok_budgets), "crash_runs": len(crash_budgets),
        "ok_budget_max": gap_ok_max,
        "crash_budget_min": any_crash_budget_min,
        "gap_ok_max": max((r["gap"] for r in gap_rows
                           if r["outcome"] == "ok" and r["gap"] is not None), default=None),
        "gap_crash_min": min((r["gap"] for r in gap_rows
                              if r["outcome"] != "ok" and r["gap"] is not None), default=None),
        "gap_overall_min": min(r["gap"] for r in gap_rows if r["gap"] is not None),
        "gap_overall_max": max(r["gap"] for r in gap_rows if r["gap"] is not None),
        "rows": gap_rows,
    }
    print("budget:", {k: v for k, v in budget.items() if k != "rows"})

    env_shift_bytes = ((gap_padded["gap_min"] or 0) - (gap_base["gap_min"] or 0)
                       + (gap_padded["gap_max"] or 0) - (gap_base["gap_max"] or 0)) / 2
    env_delta_bytes = (gap_padded["environ_bytes"] or 0) - (gap_base["environ_bytes"] or 0)
    payload = {
        "meta": {"stack_kb": 512, "band_depths": len(BAND_DEPTHS),
                 "band_runs_per_depth": BAND_RUNS, "band_runs": base_band["runs"],
                 "gap_runs_per_env": ENV_RUNS, "gap_runs": len(gap_rows),
                 "random_offset_bytes": 8192,
                 "random_offset_levels": round(8192 / 192, 1),
                 "padded_var_bytes": 4096},
        "band": base_band,
        "gap_distribution": {"base": gap_base, "padded": gap_padded, "small": gaps(small)},
        "gap_budget": budget,
        "environ_shift": {
            "delta_bytes": env_delta_bytes, "shift_bytes_mean": round(env_shift_bytes, 1),
            "predicted_levels": round(env_delta_bytes / 192, 1),
            "shift_levels": round(env_shift_bytes / 192, 1),
        },
        "kernel_reference": kernel_reference(),
    }
    save("15_ulimit_jitter.json", payload)
    print("saved 15_ulimit_jitter.json")


if __name__ == "__main__":
    main()
