# Exit 137, 139 and 143: the kernel's signal against the shell's 128+n

One process ending read through four interfaces — `Popen.returncode`, a raw wait status, a shell's
`$?` and `os.system()`'s integer — over 13 endings and five runs each on one Linux host.

## Short answer

- **`Popen.returncode` is the one field that separates the two causes.** A negative value is the
  signal that ended the child (`-9`, `-11`, `-15`); a non-negative value is the code the program
  chose, and `+137` is a program that called `exit(137)`, not a kill. The raw wait status says the
  same thing without the sign: `9` against `35,072`.
- **A shell code of `137`, `139` or `143` is `128 + signal`**, so `137` in a log has at least four
  stories: SIGKILL, `exit(137)`, a cgroup OOM kill, and a supervisor that escalated from SIGTERM
  after its grace period. The number names no sender.
- **`os.system()` returns the shell code shifted left eight bits** (`35,072` for a killed child)
  because `/bin/sh` forked, waited and exited `137`. A shell that execs its single command becomes
  that command and passes the bare signal: `/bin/bash -c` gave `9`, and two commands after the
  killed one gave `0`.
- **A SIGTERM handler that calls `sys.exit(0)` erases the signal.** The shell prints `0`, and `143`
  never appears; a handler that calls `sys.exit(143)` leaves an ordinary exit that also prints
  `143`, so the shell code cannot tell the two apart and the Python returncode can.
- **GNU `timeout` reports its own `124` when the deadline fires.** `--preserve-status` passes the
  command's ending through, and `-s KILL` returns `137` only through a shell: a parent that spawns
  `timeout` itself reads `-9`, because timeout puts itself in the process group it signals.

## Run it

    python3 -m pytest tests -q

    43 passed in 0.34s

No third-party packages: the module and the tests use the standard library, and Python 3.12 is
enough. The probes below need Linux with `/proc` and the shells they measure.

## Classify an ending you already have

`exitverdict.classify()` takes the number in your hand and returns a `Verdict` with the kind, the
action, the signal name, the core flag and a one-sentence detail. It never treats a positive code
as a signal; pass `shell_only=True` when the number came from a shell, and the verdict is marked
`ambiguous_shell_code`.

    $ python3 -c "import sys; sys.path.insert(0,'sandbox'); import exitverdict as ev; print(ev.classify(-9).kind, ev.classify(-9).action, ev.classify(137).kind, ev.classify(137, shell_only=True).ambiguous_shell_code)"
    sigkill find_sender exit_failure True

`classify_wait_status(status)` reads the raw integer instead, and `run_watched(command, timeout=...)`
runs a child under a deadline: SIGTERM, then SIGKILL after `term_grace`, with `timed_out=True` on
the verdict. `parse_memory_events()` and `oom_kill_delta()` turn a cgroup's `memory.events` before
and after into the evidence that separates an OOM kill from a manual one.

## What it measured

Four notations for the same ending, five runs per cell, all cells identical across the runs:

| Ending | `Popen.returncode` | raw wait status | `/bin/sh $?` | `os.system()` |
|---|---|---|---|---|
| Normal exit, status 0 | 0 | 0 | 0 | 0 |
| Normal exit, status 1 | 1 | 256 | 1 | 256 |
| A program that calls `exit(137)` | 137 | 35,072 | 137 | 35,072 |
| SIGKILL (signal 9) | -9 | 9 | 137 | 35,072 |
| SIGSEGV (signal 11) | -11 | 11 | 139 | 35,584 |
| SIGTERM (15), no handler | -15 | 15 | 143 | 36,608 |
| SIGTERM, handler exits 143 | 143 | 36,608 | 143 | 36,608 |

Signal to reap, median of five runs after a READY handshake: SIGKILL `1.126 ms`, SIGSEGV
`1.124 ms`, SIGTERM `1.107 ms`. A SIGTERM-ignoring child survived 200 ms and died of SIGKILL at
`201.326 ms`. GNU `timeout` with a 200 ms deadline: `124` at `203.5 ms`, `143` with
`--preserve-status`, `137` with `-s KILL`, and `137` at `402.9 ms` for `--kill-after=200ms`
against a child that ignores TERM.

`results/` holds the seven probe records: the host and its limits, the 13-ending matrix with the
fork/exec block, the SIGKILL and `RLIMIT_AS` probes, the SIGTERM cases, the timeout forms, the
SIGSEGV probe with `WCOREDUMP`, and every quoted documentation line with its source file.

## What it cannot tell you

- One host, one kernel, one CPython build. bash 5.2.37 was measured beside `/bin/dash`; zsh, ksh,
  Windows exit codes and 32-bit platforms were not.
- The cgroup v2 OOM kill was not executed: the sandbox has no cgroup filesystem, so that path rests
  on the kernel documentation and the `memory.events` format is tested by parsing it, not by killing
  a cgroup. Kubernetes `OOMKilled`, `exitCode 137` and the 30-second grace period are quoted from
  the vendor pages and were not reproduced.
- No core file exists here (`RLIMIT_CORE` 0/0), so the `WCOREDUMP` bit appears only through
  `os.WCOREDUMP(11 | 0x80)`; `(core dumped)` was never printed by this host.
- A millisecond figure runs from the signal (or the trigger byte) to `wait()` returning, after a
  READY handshake. Python startup is excluded, and the SIGKILL victim's RSS is an idle interpreter.
- The shell code is a property of the interface, not of the event. Nothing in `137` tells you which
  of the four stories happened; only the returncode, the raw status or the cgroup counter can.

Article: <https://techbobby.com/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/>
