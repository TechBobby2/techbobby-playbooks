#!/usr/bin/env python3
"""One ending, four notations: Popen.returncode, raw wait status, /bin/sh $?, os.system status.

Thirteen endings, five runs each. Each run starts a fresh child for each view, so the views never
share a process or a status. Every view is read twice, through /bin/sh and through bash, and the
shell's own word for a signal death is kept beside its number. A last block measures the two ways
a shell can hand an ending back: fork and wait, or exec the command itself.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sigprobe  # noqa: E402

CASES = {
    "exit256": {
        "label": "A program that calls exit(256)",
        "code": "import sys; sys.exit(256)",
    },
    "exit257": {
        "label": "A program that calls exit(257)",
        "code": "import sys; sys.exit(257)",
    },
    "exit0": {
        "label": "Normal exit, code 0",
        "code": "import sys; sys.exit(0)",
    },
    "exit1": {
        "label": "Normal exit, code 1",
        "code": "import sys; sys.exit(1)",
    },
    "exit137": {
        "label": "A program that calls exit(137)",
        "code": "import sys; sys.exit(137)",
    },
    "sigkill": {
        "label": "SIGKILL (signal 9), sent to itself",
        "code": "import os, signal; os.kill(os.getpid(), signal.SIGKILL)",
    },
    "sigterm": {
        "label": "SIGTERM (signal 15), no handler",
        "code": "import os, signal; os.kill(os.getpid(), signal.SIGTERM)",
    },
    "sigterm_exit0": {
        "label": "SIGTERM, handler exits 0",
        "code": ("import os, signal, sys; "
                 "signal.signal(signal.SIGTERM, lambda *a: sys.exit(0)); "
                 "os.kill(os.getpid(), signal.SIGTERM)"),
    },
    "sigterm_exit143": {
        "label": "SIGTERM, handler exits 143",
        "code": ("import os, signal, sys; "
                 "signal.signal(signal.SIGTERM, lambda *a: sys.exit(143)); "
                 "os.kill(os.getpid(), signal.SIGTERM)"),
    },
    "sigint": {
        "label": "SIGINT (signal 2), Python default",
        "code": "import os, signal; os.kill(os.getpid(), signal.SIGINT)",
    },
    "sigquit": {
        "label": "SIGQUIT (signal 3), default",
        "code": "import os, signal; os.kill(os.getpid(), signal.SIGQUIT)",
    },
    "sigabrt": {
        "label": "SIGABRT (signal 6), os.abort()",
        "code": "import os; os.abort()",
    },
    "sigsegv": {
        "label": "SIGSEGV (signal 11), ctypes null deref",
        "code": "import ctypes; ctypes.string_at(0)",
    },
}

RUNS = 5


SIGNALS = {"SIGINT": 2, "SIGQUIT": 3, "SIGABRT": 6, "SIGKILL": 9, "SIGSEGV": 11, "SIGTERM": 15}


def naming() -> dict:
    """What the standard library calls each number, so the page can cite a record, not memory."""
    return {str(number): {"strsignal": signal.strsignal(number),
                          "name": signal.Signals(number).name}
            for name, number in SIGNALS.items()}


def one_run(code: str) -> dict:
    popen = sigprobe.popen(code)
    raw = sigprobe.raw_status(code)
    shell = sigprobe.shell_view(code)
    bash = sigprobe.bash_view(code)
    system = sigprobe.os_system_view(code)
    return {"popen": popen, "raw": raw, "shell": shell, "bash": bash, "system": system}


def shell_exec() -> dict:
    """The fork-and-wait path and the exec path, which os.system tells apart only by its status.

    ``os.system`` runs ``/bin/sh -c CMD``. A shell that forks and reaps the command writes 137 and
    exits 137, so the caller reads 137 << 8. A shell that runs a single command by exec *is* that
    command, so the kernel's signal reaches the caller as the bare status.
    """
    command = sigprobe.shell_command(CASES["sigkill"]["code"])
    layouts = {"single": command, "two_commands": f"{command} ; true"}
    out = {}
    for shell in ("/bin/sh", "/bin/bash"):
        if not os.path.exists(shell):
            continue
        for layout, text in layouts.items():
            argv = [shell, "-c", text]
            runs = [sigprobe.status_of(argv) for _ in range(RUNS)]
            first = runs[0]
            statuses = [run["status"] for run in runs]
            stderr = subprocess.run(argv, capture_output=True, text=True).stderr.strip()
            out[f"{shell.rsplit('/', 1)[-1]}_{layout}"] = {
                "shell": os.path.realpath(shell),
                "command": text,
                "statuses": statuses,
                "consistent": len(set(statuses)) == 1,
                "status": first["status"],
                "kind": first["kind"],
                "exit_code": first["exit_code"],
                "signal": first["signal"],
                "exitcode_api": first["exitcode_api"],
                "stderr": stderr,
            }
            print(f"exec {shell:9} {layout:12} status={first['status']:>6} "
                  f"kind={first['kind']:6} rc={first['exitcode_api']!r:>5} "
                  f"stderr={stderr!r}")
    return out


def main() -> None:
    records = {}
    for name, case in CASES.items():
        runs = [one_run(case["code"]) for _ in range(RUNS)]
        popen_codes = [run["popen"]["returncode"] for run in runs]
        raw_statuses = [run["raw"]["status"] for run in runs]
        shell_codes = [run["shell"]["shell_code"] for run in runs]
        bash_codes = [run["bash"]["shell_code"] for run in runs]
        system_statuses = [run["system"]["status"] for run in runs]
        first = runs[0]
        consistent = (len(set(popen_codes)) == 1 and len(set(raw_statuses)) == 1
                      and len(set(shell_codes)) == 1 and len(set(bash_codes)) == 1
                      and len(set(system_statuses)) == 1)
        records[name] = {
            "label": case["label"],
            "code": case["code"],
            "runs": runs,
            "consistent": consistent,
            "popen_returncode": popen_codes[0],
            "raw_status": raw_statuses[0],
            "raw_kind": first["raw"]["kind"],
            "raw_exit_code": first["raw"]["exit_code"],
            "raw_signal": first["raw"]["signal"],
            "raw_core_dumped": first["raw"]["core_dumped"],
            "raw_exitcode_api": first["raw"]["exitcode_api"],
            "shell_code": shell_codes[0],
            "shell_path": first["shell"]["shell"],
            "shell_stderr": first["shell"]["stderr"],
            "bash_code": bash_codes[0],
            "bash_path": first["bash"]["shell"],
            "bash_stderr": first["bash"]["stderr"],
            "system_status": system_statuses[0],
            "system_decoded": first["system"]["decoded"],
            "stderr_lines": first["popen"]["stderr_lines"],
            "stderr_first": first["popen"]["stderr_first"],
        }
        print(f"{name:18} popen={popen_codes[0]:>5} raw={raw_statuses[0]:>6} "
              f"sh={shell_codes[0]:>4} bash={bash_codes[0]:>4} system={system_statuses[0]:>6} "
              f"word={first['shell']['stderr']!r} consistent={consistent}")
    sigprobe.write("02_shellmap.json", {"runs_each": RUNS, "cases": records, "naming": naming(),
                                        "shell_exec": shell_exec()})


if __name__ == "__main__":
    main()
