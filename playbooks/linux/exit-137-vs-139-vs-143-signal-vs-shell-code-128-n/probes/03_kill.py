#!/usr/bin/env python3
"""137 in detail: a handshake SIGKILL, the self-exit look-alike, RLIMIT_AS pressure, cgroup facts."""
from __future__ import annotations

import json
import os
import pathlib
import signal
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sigprobe  # noqa: E402

RUNS = 5
BLOCKER = ("import sys; sys.stdout.write('READY\\n'); sys.stdout.flush(); sys.stdin.read()")
ALLOC = r"""
import json, resource, sys
limit = 256 * 1024 * 1024
chunk = 16 * 1024 * 1024
resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
chunks = []
try:
    while True:
        chunks.append(bytearray(chunk))
except MemoryError:
    pass
fields = {}
for line in open('/proc/self/status'):
    key = line.split(':')[0]
    if key in ('VmPeak', 'VmSize', 'VmRSS', 'VmHWM'):
        fields[key] = int(line.split()[1])
print(json.dumps({'limit_bytes': limit, 'chunk_bytes': chunk, 'chunks': len(chunks),
                  'allocated_bytes': len(chunks) * chunk, **fields}))
sys.exit(1)
"""


def handshake_kill(sig: int) -> dict:
    started = time.perf_counter()
    child = subprocess.Popen([sys.executable, "-c", BLOCKER], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    line = child.stdout.readline().strip() if child.stdout else ""
    if line != "READY":
        child.kill()
        child.wait()
        return {"ready": False}
    rss = sigprobe.proc_field(child.pid, "VmRSS")
    hwm = sigprobe.proc_field(child.pid, "VmHWM")
    sent = time.perf_counter()
    os.kill(child.pid, sig)
    returncode = child.wait(timeout=10)
    reaped = time.perf_counter()
    stderr = child.stderr.read().strip() if child.stderr else ""
    removed = sigprobe.proc_field(child.pid, "VmRSS")
    child.stdin.close()
    return {"ready": True, "pid": child.pid, "returncode": returncode,
            "vm_rss_kb": rss, "vm_hwm_kb": hwm, "after_reap_rss_kb": removed,
            "startup_ms": round((sent - started) * 1000, 3),
            "signal_to_reap_ms": round((reaped - sent) * 1000, 3),
            "stderr": stderr[:120]}


def main() -> None:
    # ---- A. SIGKILL after a READY handshake, five runs
    kills = [handshake_kill(signal.SIGKILL) for _ in range(RUNS)]
    kill_ms = sigprobe.summary([k["signal_to_reap_ms"] for k in kills if k.get("ready")])
    print("SIGKILL:", [k.get("returncode") for k in kills], kill_ms)

    # ---- B. Can a handler be installed for SIGKILL?
    install_code = ("import signal\n"
                    "try:\n"
                    "    signal.signal(signal.SIGKILL, lambda *a: None)\n"
                    "    print('installed')\n"
                    "except OSError as exc:\n"
                    "    print('OSError', exc.errno, exc.strerror)\n")
    probe = subprocess.run([sys.executable, "-c", install_code], capture_output=True, text=True)
    install_line = probe.stdout.strip()

    # ---- C. A program that calls exit(137) five times, three views
    lookalike = []
    for _ in range(RUNS):
        popen = sigprobe.popen("import sys; sys.exit(137)")
        raw = sigprobe.raw_status("import sys; sys.exit(137)")
        shell = sigprobe.shell_view("import sys; sys.exit(137)")
        lookalike.append({"popen_returncode": popen["returncode"], "raw": raw, "shell": shell})
    print("exit(137):", lookalike[0])

    # ---- D. RLIMIT_AS allocation failure, five runs
    allocs = []
    for _ in range(RUNS):
        done = subprocess.run([sys.executable, "-c", ALLOC], capture_output=True, text=True,
                              timeout=60)
        body = json.loads(done.stdout.strip().splitlines()[-1])
        body["returncode"] = done.returncode
        body["stderr"] = done.stderr.strip()[:120]
        allocs.append(body)
    print("RLIMIT_AS:", allocs[0]["allocated_bytes"], allocs[0]["VmHWM"], allocs[0]["returncode"])

    # ---- E. cgroup and kernel-log access on this host
    def read(path: str) -> str:
        try:
            return pathlib.Path(path).read_text(encoding="utf-8").strip()[:200]
        except OSError as exc:
            return f"{type(exc).__name__}: {exc.strerror or exc}"

    vmstat_before = {}
    for line in pathlib.Path("/proc/vmstat").read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] in ("oom_kill", "pgfault"):
            vmstat_before[parts[0]] = int(parts[1])
    cgroup = {
        "cgroup_path": read("/proc/self/cgroup"),
        "sys_fs_cgroup_exists": os.path.exists("/sys/fs/cgroup"),
        "memory_max_read": read("/sys/fs/cgroup/memory.max"),
        "memory_events_read": read("/sys/fs/cgroup/memory.events"),
        "vmstat_oom_kill_at_end": vmstat_before,
        "dmesg_restrict": read("/proc/sys/kernel/dmesg_restrict"),
        "dev_kmsg_exists": os.path.exists("/dev/kmsg"),
    }
    dmesg = subprocess.run(["dmesg"], capture_output=True, text=True, timeout=10)
    cgroup["dmesg_exit"] = dmesg.returncode
    cgroup["dmesg_stderr"] = dmesg.stderr.strip()[:120]

    record = {
        "runs_each": RUNS,
        "blocker_code": BLOCKER,
        "sigkill": {
            "runs": kills,
            "all_ready": all(k.get("ready") for k in kills),
            "returncodes": sorted({k.get("returncode") for k in kills}),
            "signal_to_reap_ms": sigprobe.summary(
                [k["signal_to_reap_ms"] for k in kills if k.get("ready")]),
            "vm_rss_kb": sigprobe.summary([k["vm_rss_kb"] for k in kills if k.get("ready")]),
            "vm_hwm_kb": sigprobe.summary([k["vm_hwm_kb"] for k in kills if k.get("ready")]),
            "after_reap_rss_kb": [k["after_reap_rss_kb"] for k in kills if k.get("ready")],
            "stderr_lines": len(kills[0].get("stderr", "").splitlines()),
        },
        "install_sigkill": {"stdout": install_line, "returncode": probe.returncode},
        "exit137_lookalike": {
            "runs": lookalike,
            "popen_returncodes": sorted({r["popen_returncode"] for r in lookalike}),
            "raw_statuses": sorted({r["raw"]["status"] for r in lookalike}),
            "raw_exit_codes": sorted({r["raw"]["exit_code"] for r in lookalike}),
            "raw_signals": sorted({str(r["raw"]["signal"]) for r in lookalike}),
            "shell_codes": sorted({r["shell"]["shell_code"] for r in lookalike}),
        },
        "rlimit_as": {
            "runs": allocs,
            "limit_bytes": allocs[0]["limit_bytes"],
            "chunk_bytes": allocs[0]["chunk_bytes"],
            "chunks": sigprobe.summary([a["chunks"] for a in allocs]),
            "allocated_bytes": sigprobe.summary([a["allocated_bytes"] for a in allocs]),
            "vm_peak_kb": sigprobe.summary([a["VmPeak"] for a in allocs]),
            "vm_hwm_kb": sigprobe.summary([a["VmHWM"] for a in allocs]),
            "vm_rss_kb": sigprobe.summary([a["VmRSS"] for a in allocs]),
            "returncodes": sorted({a["returncode"] for a in allocs}),
            "stderr_lines": sorted({len(a["stderr"].splitlines()) for a in allocs}),
        },
        "cgroup": cgroup,
    }
    sigprobe.write("03_kill.json", record)
    print("cgroup:", cgroup)


if __name__ == "__main__":
    main()
