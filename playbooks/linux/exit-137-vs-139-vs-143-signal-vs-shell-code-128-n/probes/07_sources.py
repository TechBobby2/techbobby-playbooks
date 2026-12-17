#!/usr/bin/env python3
"""Verify every quotation against the downloaded documentation page or kernel source."""
from __future__ import annotations

import hashlib
import html
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
SOURCES = HERE.parent / "sources"
sys.path.insert(0, str(HERE))
import sigprobe  # noqa: E402

QUOTES = [
    ("bash_128n", "bash.1.html", "https://manpages.debian.org/bookworm/bash/bash.1.en.html",
     "When a command terminates on a fatal signal N, bash uses the value of 128+N as the exit status."),
    ("bash_126_127", "bash.1.html", "https://manpages.debian.org/bookworm/bash/bash.1.en.html",
     "If a command is not found, the child process created to execute it returns a status of 127. "
     "If a command is found but is not executable, the return status is 126."),
    ("py_returncode", "python-subprocess.html", "https://docs.python.org/3/library/subprocess.html",
     "A negative value -N indicates that the child was terminated by signal N (POSIX only)."),
    ("py_shell_note", "python-subprocess.html", "https://docs.python.org/3/library/subprocess.html",
     "When shell=True, the return code reflects the exit status of the shell itself "
     "(e.g. /bin/sh), which may map signals to codes such as 128+N."),
    ("py_waitstatus", "python-os.html", "https://docs.python.org/3/library/os.html",
     "If the process was terminated by a signal (if WIFSIGNALED(status) is true), return -signum "
     "where signum is the number of the signal that caused the process to terminate "
     "(return -WTERMSIG(status)): result less than 0."),
    ("signal_kill", "signal.7.html", "https://man7.org/linux/man-pages/man7/signal.7.html",
     "The signals SIGKILL and SIGSTOP cannot be caught, blocked, or ignored."),
    ("signal_sigsegv", "signal.7.html", "https://man7.org/linux/man-pages/man7/signal.7.html",
     "SIGSEGV P1990 Core Invalid memory reference"),
    ("signal_sigterm", "signal.7.html", "https://man7.org/linux/man-pages/man7/signal.7.html",
     "SIGTERM P1990 Term Termination signal"),
    ("signal_sigquit", "signal.7.html", "https://man7.org/linux/man-pages/man7/signal.7.html",
     "SIGQUIT P1990 Core Quit from keyboard"),
    ("signal_sigabrt", "signal.7.html", "https://man7.org/linux/man-pages/man7/signal.7.html",
     "SIGABRT P1990 Core Abort signal from abort(3)"),
    ("core_rlimit", "core.5.html", "https://man7.org/linux/man-pages/man5/core.5.html",
     "A process can set its soft RLIMIT_CORE resource limit to place an upper limit on the size "
     "of the core dump file that will be produced if it receives a \"core dump\" signal"),
    ("core_zero", "core.5.html", "https://man7.org/linux/man-pages/man5/core.5.html",
     "The RLIMIT_CORE (core file size) or RLIMIT_FSIZE (file size) resource limits for the "
     "process are set to zero; see getrlimit(2) and the documentation of the shell's ulimit "
     "command (limit in csh(1))."),
    ("timeout_124", "timeout.1.html",
     "https://manpages.debian.org/bookworm/coreutils/timeout.1.en.html",
     "124 if COMMAND times out, and --preserve-status is not specified"),
    ("timeout_137", "timeout.1.html",
     "https://manpages.debian.org/bookworm/coreutils/timeout.1.en.html",
     "137 if COMMAND (or timeout itself) is sent the KILL (9) signal (128+9)"),
    ("timeout_preserve", "timeout.1.html",
     "https://manpages.debian.org/bookworm/coreutils/timeout.1.en.html",
     "--preserve-status exit with the same status as COMMAND, even when the command times out"),
    ("cgroup_max", "cgroup-v2.rst",
     "https://docs.kernel.org/admin-guide/cgroup-v2.html",
     "Memory usage hard limit. This is the main mechanism to limit memory usage of a cgroup. "
     "If a cgroup's memory usage reaches this limit and can't be reduced, the OOM killer is "
     "invoked in the cgroup."),
    ("k8s_grace_default", "k8s-pod-lifecycle.html",
     "https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/",
     "A Pod is granted a term to terminate gracefully, which defaults to 30 seconds."),
    ("k8s_kill_after_grace", "k8s-pod-lifecycle.html",
     "https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/",
     "Once the grace period has expired, the KILL signal is sent to any remaining processes"),
    ("k8s_describe", "k8s-assign-memory.html",
     "https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/",
     "exitCode: 137 finishedAt: 2017-06-20T20:52:19Z reason: OOMKilled"),
    ("cgroup_oom_kill", "cgroup-v2.rst",
     "https://docs.kernel.org/admin-guide/cgroup-v2.html",
     "The number of processes belonging to this cgroup killed by any kind of OOM killer."),
]


def normalized_html(path: pathlib.Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    return " ".join(html.unescape(text).split())


def normalized_rst(path: pathlib.Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def line_of(path: pathlib.Path, quote: str) -> tuple[int, int]:
    """The line where the first word of the quote appears, and how many lines it covers."""
    lines = path.read_text(encoding="utf-8").splitlines()
    flat, offsets = [], []
    for number, line in enumerate(lines, start=1):
        words = line.split()
        for word in words:
            flat.append(word)
            offsets.append(number)
    wanted = quote.split()
    for start in range(len(flat) - len(wanted) + 1):
        if flat[start:start + len(wanted)] == wanted:
            end = offsets[start + len(wanted) - 1]
            return offsets[start], end - offsets[start] + 1
    raise ValueError("not found: " + quote[:60])


def main() -> None:
    quotes = {}
    files = {}
    missing = []
    for key, filename, url, quote in QUOTES:
        path = SOURCES / filename
        raw = path.read_bytes()
        files[filename] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "url": url}
        if filename.endswith(".rst"):
            text = normalized_rst(path)
            found = quote in text
            line, lines = line_of(path, quote) if found else (0, 0)
            quotes[key] = {"kind": "documentation", "file": filename, "url": url,
                           "quote": quote, "verified": found, "line": line, "lines": lines}
        else:
            text = normalized_html(path)
            index = text.find(quote)
            found = index >= 0
            quotes[key] = {"kind": "documentation", "file": filename, "url": url,
                           "quote": quote, "verified": found, "offset": index}
        if not found:
            missing.append(key)
        print(f"{key:16} {'ok' if found else 'MISSING':8} {filename}")
    if missing:
        raise SystemExit("missing quotations: " + ", ".join(missing))
    sigprobe.write("07_sources.json", {"files": files, "quotes": quotes,
                                       "checked": len(quotes)})
    print(f"{len(quotes)} quotations verified")


if __name__ == "__main__":
    main()
