"""Overcommit mode 0 against /proc/meminfo: CommitLimit was not the ceiling.

    python3 probes/18_overcommit.py    # writes results/18_overcommit.json

In mode 0 (OVERCOMMIT_GUESS) __vm_enough_memory() in mm/util.c compares one request with
totalram_pages() + total_swap_pages, not with CommitLimit. On this host the ceiling run
found a bytearray ceiling of 2,042 MiB under RLIMIT_DATA 2,048 MiB, and /proc/meminfo
reports CommitLimit 1,964 MiB (50% of RAM plus swap, the mode-2 limit). This probe reads
the meminfo fields and repeats the 2,042 and 2,043 MiB bytearray calls in fresh children
with the same child script as 02_ceiling, so the comparison is measured, not inferred.
"""
from __future__ import annotations

import json
import subprocess
import sys

from common import save

MIB = 1024 * 1024
RUNS = 5
ASK_MIB = 2042
NEXT_MIB = 2043

CHILD = r"""
import json, os, resource, sys
ask_mib = int(sys.argv[1])
MIB = 1024 * 1024
def vm():
    out = {}
    for line in open("/proc/self/status"):
        if line.startswith(("VmSize:", "VmRSS:", "VmData:")):
            k, v = line.split(":", 1)
            out[k.strip().lower()] = int(v.split()[0]) // 1024
    return out
soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
before = vm()
out = {"ask_mib": ask_mib, "rlimit_data": soft, "before": before}
try:
    buf = bytearray(ask_mib * MIB)
    out["bytes"] = len(buf)
    del buf
    out["ok"] = True
    out["after"] = vm()
except BaseException as exc:
    cls = type(exc)
    out["ok"] = False
    out["class"] = cls.__name__
    out["module"] = cls.__module__
    out["message"] = " ".join(str(exc).split())[:200]
print(json.dumps(out))
"""


def meminfo() -> dict:
    fields = {}
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            key, _, rest = line.partition(":")
            parts = rest.split()
            if key in ("MemTotal", "SwapTotal", "CommitLimit", "Committed_AS"):
                fields[key] = int(parts[0]) // 1024 if parts else 0
    return fields


def sysctl(name: str) -> str:
    path = "/proc/sys/" + name.replace(".", "/")
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def child(ask_mib: int) -> dict:
    done = subprocess.run([sys.executable, "-c", CHILD, str(ask_mib)],
                          capture_output=True, text=True, timeout=120)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    if not lines:
        return {"ok": False, "class": "NoOutput", "message": done.stderr[-200:],
                "ask_mib": ask_mib}
    return json.loads(lines[-1])


def main() -> None:
    reads = [meminfo() for _ in range(RUNS)]
    first = reads[0]
    settings = {name: sysctl("vm." + name) for name in
                ("overcommit_memory", "overcommit_ratio", "overcommit_kbytes")}
    ratio = int(settings["overcommit_ratio"] or 0)
    kbytes = int(settings["overcommit_kbytes"] or 0)
    if kbytes:
        from_ratio_mib = kbytes // 1024 + first["SwapTotal"]
    else:
        from_ratio_mib = first["MemTotal"] * ratio // 100 + first["SwapTotal"]
    trials = []
    for _ in range(RUNS):
        at = child(ASK_MIB)
        above = child(NEXT_MIB)
        trials.append({
            "at_ceiling_mib": ASK_MIB, "at_ceiling_ok": bool(at.get("ok")),
            "at_ceiling_bytes": at.get("bytes"),
            "at_ceiling_before_vmdata_mib": at.get("before", {}).get("vmdata"),
            "next_mib": NEXT_MIB, "next_ok": bool(above.get("ok")),
            "next_class": above.get("class"), "next_module": above.get("module"),
            "next_message": above.get("message"),
            "rlimit_data": at.get("rlimit_data"),
        })
        print(f"run {len(trials)}: {ASK_MIB} MiB ok={at.get('ok')} bytes={at.get('bytes')} "
              f"| {NEXT_MIB} MiB ok={above.get('ok')} {above.get('class')}")
    payload = {
        "meta": {"runs_each": RUNS, "request_mib": ASK_MIB, "next_mib": NEXT_MIB,
                 "limit_mib": (trials[0]["rlimit_data"] or 0) // MIB},
        "meminfo": first,
        "meminfo_reads": reads,
        "sysctl": settings,
        "formula": {
            "commit_limit_from_ratio_mib": from_ratio_mib,
            "commit_limit_matches_proc": from_ratio_mib == first["CommitLimit"],
            "mem_plus_swap_mib": first["MemTotal"] + first["SwapTotal"],
        },
        "trials": trials,
        "at_ceiling_succeeded_runs": sum(1 for row in trials if row["at_ceiling_ok"]),
        "next_failed_runs": sum(1 for row in trials if not row["next_ok"]),
        "identical_runs": sum(1 for row in trials if row == trials[0]),
        "request_above_commit_limit": ASK_MIB > first["CommitLimit"],
        "request_below_mem_plus_swap": ASK_MIB <= first["MemTotal"] + first["SwapTotal"],
        "commit_limit_not_enforced_in_mode": (settings["overcommit_memory"] == "0"
                                              and all(row["at_ceiling_ok"] for row in trials)
                                              and ASK_MIB > first["CommitLimit"]),
    }
    save("18_overcommit.json", payload)
    print(json.dumps({"meminfo": first, "sysctl": settings, "formula": payload["formula"],
                      "at_ceiling_succeeded_runs": payload["at_ceiling_succeeded_runs"],
                      "next_failed_runs": payload["next_failed_runs"],
                      "identical_runs": payload["identical_runs"],
                      "request_above_commit_limit": payload["request_above_commit_limit"],
                      "request_below_mem_plus_swap": payload["request_below_mem_plus_swap"]},
                     indent=1))


if __name__ == "__main__":
    main()
