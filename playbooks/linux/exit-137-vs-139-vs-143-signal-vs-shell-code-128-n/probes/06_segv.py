#!/usr/bin/env python3
"""139 in detail: a ctypes null dereference with and without faulthandler, the core file flag,
and the three conditions a core dump needs."""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sigprobe  # noqa: E402

RUNS = 5
READY = ("sys.stdout.write('READY\\n'); sys.stdout.flush(); "
         "sys.stdin.buffer.read(1)")


def crash_child(faulthandler: bool) -> str:
    head = "import faulthandler, sys, ctypes\nfaulthandler.enable()\n" if faulthandler \
        else "import sys, ctypes\n"
    return head + READY + "\nctypes.string_at(0)\n"


def run_crash(faulthandler: bool, cwd: str) -> dict:
    child = subprocess.Popen([sys.executable, "-c", crash_child(faulthandler)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, cwd=cwd)
    line = child.stdout.readline().strip() if child.stdout else ""
    if line != "READY":
        child.kill()
        child.wait()
        return {"ready": False}
    sent = time.perf_counter()
    child.stdin.write("x")
    child.stdin.flush()
    returncode = child.wait(timeout=10)
    reaped = time.perf_counter()
    stderr = child.stderr.read() if child.stderr else ""
    child.stdin.close()
    return {"ready": True, "returncode": returncode,
            "trigger_to_reap_ms": round((reaped - sent) * 1000, 3),
            "stderr_lines": len(stderr.strip().splitlines()),
            "stderr_head": stderr.strip().splitlines()[:3]}


def raw_signal(code: str) -> dict:
    """One direct fork: the raw wait status, including the WCOREDUMP bit."""
    return sigprobe.raw_status(code)


def main() -> None:
    workdir = HERE.parent / "scratch" / "corecheck"
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)

    with_fh = [run_crash(True, str(workdir)) for _ in range(RUNS)]
    without_fh = [run_crash(False, str(workdir)) for _ in range(RUNS)]
    core_files_after = sorted(os.listdir(workdir))

    core_codes = {
        "sigsegv": "import ctypes; ctypes.string_at(0)",
        "sigquit": "import os, signal; os.kill(os.getpid(), signal.SIGQUIT)",
        "sigabrt": "import os; os.abort()",
    }
    raw = {}
    for name, code in core_codes.items():
        runs = [raw_signal(code) for _ in range(RUNS)]
        raw[name] = {
            "runs": runs,
            "statuses": sorted({r["status"] for r in runs}),
            "signals": sorted({r["signal"] for r in runs}),
            "core_dumped": sorted({r["core_dumped"] for r in runs}),
        }

    raise_core = ("import resource\n"
                  "try:\n"
                  "    resource.setrlimit(resource.RLIMIT_CORE, "
                  "(resource.RLIM_INFINITY, resource.RLIM_INFINITY))\n"
                  "    print('raised')\n"
                  "except Exception as exc:\n"
                  "    print(type(exc).__name__, str(exc))\n")
    probe = subprocess.run([sys.executable, "-c", raise_core], capture_output=True, text=True)
    ulimit = subprocess.run(["/bin/sh", "-c", "ulimit -c unlimited"], capture_output=True,
                            text=True)
    dmesg = subprocess.run(["dmesg"], capture_output=True, text=True)

    record = {
        "runs_each": RUNS,
        "with_faulthandler": {
            "runs": with_fh,
            "returncodes": sorted({r.get("returncode") for r in with_fh}),
            "trigger_to_reap_ms": sigprobe.summary(
                [r["trigger_to_reap_ms"] for r in with_fh if r.get("ready")]),
            "stderr_lines": sorted({r.get("stderr_lines") for r in with_fh}),
            "stderr_head": with_fh[0].get("stderr_head"),
        },
        "without_faulthandler": {
            "runs": without_fh,
            "returncodes": sorted({r.get("returncode") for r in without_fh}),
            "trigger_to_reap_ms": sigprobe.summary(
                [r["trigger_to_reap_ms"] for r in without_fh if r.get("ready")]),
            "stderr_lines": sorted({r.get("stderr_lines") for r in without_fh}),
            "stderr_head": without_fh[0].get("stderr_head"),
        },
        "core_files_after": core_files_after,
        "raw_signals": raw,
        "raise_core_limit": {"stdout": probe.stdout.strip(), "returncode": probe.returncode},
        "sh_ulimit_c": {"stderr": ulimit.stderr.strip()[:120], "returncode": ulimit.returncode},
        "core_pattern": pathlib.Path("/proc/sys/kernel/core_pattern").read_text().strip(),
        "core_uses_pid": pathlib.Path("/proc/sys/kernel/core_uses_pid").read_text().strip(),
        "dmesg_restrict": pathlib.Path("/proc/sys/kernel/dmesg_restrict").read_text().strip(),
        "dmesg_exit": dmesg.returncode,
        "dmesg_stderr": dmesg.stderr.strip()[:120],
    }
    sigprobe.write("06_segv.json", record)
    print("with fh:", record["with_faulthandler"]["returncodes"],
          record["with_faulthandler"]["stderr_head"])
    print("without fh:", record["without_faulthandler"]["returncodes"],
          record["without_faulthandler"]["stderr_lines"])
    print("core files:", core_files_after, "raise:", probe.stdout.strip(),
          "ulimit:", ulimit.returncode, ulimit.stderr.strip())


if __name__ == "__main__":
    main()
