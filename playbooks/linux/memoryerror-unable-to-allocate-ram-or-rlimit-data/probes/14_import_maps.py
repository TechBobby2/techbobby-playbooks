"""Where numpy's import cost goes: /proc/self/maps before and after, and the OpenBLAS thread pool.

    python3 probes/14_import_maps.py    # writes results/14_import_maps.json (about two minutes)

Each row is a fresh child process. The child reads /proc/self/status and /proc/self/maps,
imports numpy once, reads them again, and reports the growth grouped by permission and path.
The OPENBLAS_NUM_THREADS rows repeat the same child with the variable set, and the ceiling
rows repeat the data_512 numpy_zeros cell of 02_ceiling.py with the variable set.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys

from common import HERE, save

_spec = importlib.util.spec_from_file_location("probe02", HERE / "02_ceiling.py")
probe02 = importlib.util.module_from_spec(_spec)
sys.modules["probe02"] = probe02
_spec.loader.exec_module(probe02)

CHILD = r"""
import json, os, sys

def status():
    out = {}
    for line in open("/proc/self/status"):
        if line.startswith(("VmSize:", "VmRSS:", "VmData:")):
            key, value = line.split(":", 1)
            out[key.rstrip(":")] = int(value.split()[0]) // 1024
    return out

def maps():
    rows = []
    for line in open("/proc/self/maps"):
        parts = line.split(None, 5)
        addr, perms = parts[0], parts[1]
        path = parts[5].strip() if len(parts) > 5 else ""
        start, end = (int(x, 16) for x in addr.split("-"))
        rows.append({"kb": (end - start) // 1024, "perms": perms, "path": path})
    return rows

def group(rows):
    out = {}
    for row in rows:
        key = row["perms"] + " " + (row["path"] or "[anon]")
        cur = out.setdefault(key, {"kb": 0, "maps": 0})
        cur["kb"] += row["kb"]
        cur["maps"] += 1
    return out

before_status, before_maps = status(), maps()
import numpy  # noqa: F401
after_status, after_maps = status(), maps()
gb, ga = group(before_maps), group(after_maps)
growth = []
for key in set(gb) | set(ga):
    b = gb.get(key, {"kb": 0, "maps": 0})
    a = ga.get(key, {"kb": 0, "maps": 0})
    if a["kb"] != b["kb"] or a["maps"] != b["maps"]:
        growth.append({"key": key, "before_kb": b["kb"], "after_kb": a["kb"],
                       "delta_kb": a["kb"] - b["kb"], "before_maps": b["maps"],
                       "after_maps": a["maps"]})
growth.sort(key=lambda row: -row["delta_kb"])
big = sorted((row for row in after_maps if not row["path"] and row["kb"] >= 65536),
             key=lambda row: -row["kb"])
would_charge = sum(row["kb"] for row in after_maps
                   if row["path"] == "" and row["perms"].startswith("rw")
                   and row["perms"].endswith("p"))
print(json.dumps({
    "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
    "before": before_status, "after": after_status,
    "maps_before": len(before_maps), "maps_after": len(after_maps),
    "growth": growth, "big_anon": big[:5],
    "anon_rw_private_kb": would_charge,
}))
"""

REPEATS = 5
SETTINGS = (None, "1", "4")


def child(setting: str | None) -> dict:
    env = dict(os.environ)
    env.pop("OPENBLAS_NUM_THREADS", None)
    if setting is not None:
        env["OPENBLAS_NUM_THREADS"] = setting
    done = subprocess.run([sys.executable, "-c", CHILD], capture_output=True, text=True,
                          timeout=120, env=env)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    if not lines:
        raise SystemExit(f"child produced no output: {done.stderr[-400:]}")
    return json.loads(lines[-1])


def ceiling_rows(setting: str | None) -> list[dict]:
    env = {} if setting is None else {"OPENBLAS_NUM_THREADS": setting}
    rows = []
    for _ in range(REPEATS):
        row = probe02.search("numpy_zeros", "data", 512, "vmdata", env=env)
        rows.append({"ceiling_mib": row["ceiling_mib"],
                     "first_failure_class": row["first_failure"]["class"],
                     "first_failure_message": row["first_failure"]["message"],
                     "after_import_vmdata_mib": row["baseline"]["after_import"].get("vmdata", 0),
                     "baseline_vmdata_mib": row["baseline"]["before"].get("vmdata", 0)})
    return rows


def main() -> None:
    rows = {}
    for setting in SETTINGS:
        name = "default" if setting is None else f"threads_{setting}"
        children = [child(setting) for _ in range(REPEATS)]
        first = children[0]
        rows[name] = {
            "openblas_num_threads": setting,
            "runs": REPEATS,
            "before": first["before"], "after": first["after"],
            "after_runs": [row["after"] for row in children],
            "identical_runs": sum(1 for row in children if row == first),
            "maps_before": first["maps_before"], "maps_after": first["maps_after"],
            "growth": first["growth"][:10],
            "big_anon": first["big_anon"],
            "anon_rw_private_kb": first["anon_rw_private_kb"],
            "data_512_ceiling": ceiling_rows(setting),
        }
        print(f"{name:<10} before {first['before']} after {first['after']} "
              f"maps {first['maps_before']}->{first['maps_after']} "
              f"ceiling {[row['ceiling_mib'] for row in rows[name]['data_512_ceiling']]}")
        for grow in rows[name]["growth"][:6]:
            print(f"   +{grow['delta_kb']:>8} kB {grow['key']} "
                  f"({grow['before_maps']} -> {grow['after_maps']} maps)")
    payload = {
        "meta": {"settings": len(SETTINGS), "runs_each": REPEATS, "cell": "data_512.numpy_zeros",
                 "cpus": os.cpu_count()},
        "settings": rows,
    }
    save("14_import_maps.json", payload)
    print("settings:", len(rows))


if __name__ == "__main__":
    main()
