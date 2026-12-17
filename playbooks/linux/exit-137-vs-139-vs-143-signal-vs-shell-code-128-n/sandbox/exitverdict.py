"""exitverdict.py - read a process ending from the status the OS reports, and say what to do.

Input is the number a caller actually holds: subprocess's returncode (negative for a signal),
a raw wait status from os.waitpid, or a shell's $? (128 + signal number). The module uses only
the standard library.
"""
from __future__ import annotations

import os
import signal
import subprocess
from dataclasses import dataclass, replace

SHELL_BASE = 128
CORE_SIGNALS = frozenset({signal.SIGQUIT, signal.SIGILL, signal.SIGTRAP, signal.SIGABRT,
                          signal.SIGBUS, signal.SIGFPE, signal.SIGSEGV, signal.SIGSYS,
                          signal.SIGXCPU, signal.SIGXFSZ})

KINDS = ("ok", "exit_failure", "sigkill", "oom_kill", "sigsegv", "core_dump", "sigterm",
         "other_signal", "timeout", "spawn_error", "unknown")

EXIT_HINTS = {
    124: "GNU timeout uses 124 when the command timed out without --preserve-status",
    126: "the shell uses 126 when a command is found but cannot be executed",
    127: "the shell uses 127 when a command is not found",
    137: "a shell also prints 137 for SIGKILL (128+9); this time the process exited by itself",
}


@dataclass(frozen=True)
class Verdict:
    kind: str
    action: str
    returncode: int | None
    signal: int | None
    name: str | None
    shell_code: int | None
    core_dumped: bool
    ambiguous_shell_code: bool
    timed_out: bool
    detail: str


def name_of(signum: int) -> str:
    try:
        return signal.Signals(signum).name
    except ValueError:
        return f"SIG{signum}"


def shell_code_of(returncode: int, *, shell_only: bool = False) -> int | None:
    """The number a POSIX shell would store in $? for this returncode.

    A shell code has 8 bits, so signal numbers above 127 have no shell code: -128 is the
    first returncode that cannot be written as 128 + signal.
    """
    if not isinstance(returncode, int) or isinstance(returncode, bool):
        raise ValueError(f"returncode must be an int, not {type(returncode).__name__}")
    if shell_only:
        if 0 <= returncode <= 255:
            return returncode
        raise ValueError(f"a shell exit code is 0..255, not {returncode}")
    if -127 <= returncode < 0:
        return SHELL_BASE - returncode
    if 0 <= returncode <= 255:
        return returncode
    raise ValueError(f"returncode is -128..255, not {returncode}")


def parse_memory_events(text: str) -> dict[str, int]:
    """Parse a cgroup v2 memory.events file into its counters.

    Every line is a key and an integer; a line that is not exactly that is skipped rather
    than guessed at.
    """
    counters: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            counters[parts[0]] = int(parts[1])
    return counters


def oom_kill_delta(before: dict[str, int], after: dict[str, int]) -> int:
    """How far the oom_kill counter moved between two readings of memory.events."""
    return after.get("oom_kill", 0) - before.get("oom_kill", 0)


def _from_signal(signum: int, *, returncode: int | None, core_dumped: bool,
                 oom_kill_delta: int, ambiguous: bool, timed_out: bool) -> Verdict:
    name = name_of(signum)
    shell_code = SHELL_BASE + signum if 0 < signum < 128 else None
    if signum == signal.SIGKILL:
        if oom_kill_delta > 0:
            kind, action = "oom_kill", "fix_memory_then_retry"
            detail = ("SIGKILL and memory.events oom_kill rose by "
                      f"{oom_kill_delta}: the cgroup OOM killer ended the process. Raise the "
                      "limit or cut what the process holds; a retry meets the same wall.")
        else:
            kind, action = "sigkill", "find_sender"
            detail = ("SIGKILL cannot be caught, blocked, or ignored. With no oom_kill rise "
                      "in the cgroup's memory.events the sender was a manual kill, an "
                      "orchestrator eviction, or a kernel OOM outside this cgroup; the exit "
                      "status alone cannot name it.")
    elif signum == signal.SIGSEGV:
        kind, action = "sigsegv", "debug_crash"
        detail = ("SIGSEGV: an invalid memory reference. The process was terminated by the "
                  "kernel, not by a returned error; retrying the same input repeats the "
                  "crash. Read the faulting address and core, if a core was written.")
    elif signum == signal.SIGTERM:
        kind, action = "sigterm", "check_shutdown_handler"
        detail = ("SIGTERM reached the default disposition: no handler ran, or a handler "
                  "reset SIGTERM to its default. A handler that exited normally would leave "
                  "a non-negative returncode instead.")
    elif signum in CORE_SIGNALS:
        kind, action = "core_dump", "debug_crash"
        detail = (f"{name} dumps core by default. Treat it as a crash of the process, not "
                  "as a request to stop: inspect the signal and any core file.")
    else:
        kind, action = "other_signal", "inspect_signal"
        detail = f"{name} terminated the process. Look up its default action before retrying."
    if ambiguous:
        detail += (f" A shell code of {shell_code} is also what a program that calls "
                   f"exit({shell_code}) leaves behind; confirm with the Python returncode or "
                   "the raw wait status.")
    return Verdict(kind=kind, action=action, returncode=returncode, signal=signum,
                   name=name, shell_code=shell_code, core_dumped=core_dumped,
                   ambiguous_shell_code=ambiguous, timed_out=timed_out, detail=detail)


def classify(returncode: int, *, core_dumped: bool = False, oom_kill_delta: int = 0,
             shell_only: bool = False) -> Verdict:
    """Classify a returncode. Negative values are signals (POSIX Python); shell_only reads $?.

    A value outside -127..255, a negative oom_kill_delta, and a core flag on anything but a
    signal death raise ValueError.
    """
    if core_dumped:
        signal_view = (not shell_only and returncode < 0) or (shell_only and 129 <= returncode <= 255)
        if not signal_view:
            raise ValueError("a core dump flag belongs to a process killed by a signal")
    if oom_kill_delta < 0:
        raise ValueError("oom_kill_delta cannot be negative")
    if shell_only and 129 <= returncode <= 255:
        signum = returncode - SHELL_BASE
        return _from_signal(signum, returncode=returncode, core_dumped=core_dumped,
                            oom_kill_delta=oom_kill_delta, ambiguous=True, timed_out=False)
    if returncode < 0:
        signum = -returncode
        if 0 < signum < 128:
            return _from_signal(signum, returncode=returncode, core_dumped=core_dumped,
                                oom_kill_delta=oom_kill_delta, ambiguous=False,
                                timed_out=False)
        raise ValueError(f"returncode {returncode} is outside -127..255")
    if returncode > 255:
        raise ValueError(f"returncode {returncode} is outside -127..255")
    if returncode == 0:
        return Verdict(kind="ok", action="none", returncode=0, signal=None, name=None,
                       shell_code=0, core_dumped=False, ambiguous_shell_code=False,
                       timed_out=False, detail="The process exited normally with status 0.")
    hint = EXIT_HINTS.get(returncode, "")
    detail = f"The process exited by itself with status {returncode}; no signal ended it."
    if hint:
        detail += " " + hint + "."
    return Verdict(kind="exit_failure", action="inspect_exit_code", returncode=returncode,
                   signal=None, name=None, shell_code=returncode, core_dumped=False,
                   ambiguous_shell_code=False, timed_out=False, detail=detail)


def classify_wait_status(status: int, *, oom_kill_delta: int = 0) -> Verdict:
    """Classify a raw wait status as os.waitpid returns it."""
    if not isinstance(status, int) or isinstance(status, bool) or not 0 <= status <= 65535:
        raise ValueError(f"a wait status is 0..65535, not {status!r}")
    if os.WIFSIGNALED(status):
        signum = os.WTERMSIG(status)
        return classify(-signum, core_dumped=bool(os.WCOREDUMP(status)),
                        oom_kill_delta=oom_kill_delta)
    if os.WIFEXITED(status):
        return classify(os.WEXITSTATUS(status))
    return Verdict(kind="unknown", action="inspect_wait_status", returncode=None, signal=None,
                   name=None, shell_code=None, core_dumped=False, ambiguous_shell_code=False,
                   timed_out=False, detail="The wait status is neither an exit nor a signal.")


def guarded(runner, *args, **kwargs) -> Verdict:
    """Run ``runner`` and turn the Exceptions a spawn or a timeout raises into a Verdict.

    Only Exception is caught. KeyboardInterrupt and asyncio.CancelledError derive from
    BaseException and belong to whoever interrupted the caller, so they pass through.
    """
    try:
        return runner(*args, **kwargs)
    except TimeoutError as exc:
        return Verdict(kind="timeout", action="decide_kill_or_wait", returncode=None,
                       signal=None, name=None, shell_code=None, core_dumped=False,
                       ambiguous_shell_code=False, timed_out=True,
                       detail=f"TimeoutError: {exc}")
    except OSError as exc:
        return Verdict(kind="spawn_error", action="fix_command", returncode=None, signal=None,
                       name=None, shell_code=None, core_dumped=False,
                       ambiguous_shell_code=False, timed_out=False,
                       detail=f"{type(exc).__name__}: {exc}")
    except Exception as exc:                                   # noqa: BLE001 - by design
        return Verdict(kind="unknown", action="inspect_error", returncode=None, signal=None,
                       name=None, shell_code=None, core_dumped=False,
                       ambiguous_shell_code=False, timed_out=False,
                       detail=f"{type(exc).__name__}: {exc}")


def run_watched(command: list[str], *, timeout: float | None = None,
                term_grace: float = 0.2, **kwargs) -> Verdict:
    """Run a command; on timeout send SIGTERM, wait term_grace, then SIGKILL.

    The Verdict says how the command ended and carries timed_out=True when the wrapper's own
    deadline sent the signal; its detail says whether SIGTERM or SIGKILL ended the child. A
    child that ends on its own at the deadline is not an error. A spawn failure becomes
    spawn_error rather than an exception.
    """
    def spawn() -> Verdict:
        capture = kwargs.pop("capture_output", False)
        if capture:
            kwargs.setdefault("stdout", subprocess.PIPE)
            kwargs.setdefault("stderr", subprocess.PIPE)
        child = subprocess.Popen(command, **kwargs)
        try:
            if timeout is None:
                child.communicate()
                return classify(child.returncode)
            try:
                child.communicate(timeout=timeout)
                return classify(child.returncode)
            except subprocess.TimeoutExpired:
                try:
                    child.send_signal(signal.SIGTERM)
                    sent = "SIGTERM was sent"
                except ProcessLookupError:
                    sent = "the child had already ended, so no signal was sent"
                escalation = ""
                try:
                    child.communicate(timeout=term_grace)
                except subprocess.TimeoutExpired:
                    escalation = f"; SIGKILL followed after the {term_grace:g} s grace"
                    try:
                        child.kill()
                    except ProcessLookupError:
                        pass
                    child.communicate()
                returncode = child.returncode
                verdict = classify(returncode)
                detail = (f"The wrapper's {timeout:g} s deadline fired. {sent}{escalation}. "
                          f"It ended with returncode {returncode}. " + verdict.detail)
                return replace(verdict, kind="timeout", action="raise_timeout_or_retry",
                               timed_out=True, detail=detail)
        finally:
            if child.poll() is None:                           # pragma: no cover - safety net
                try:
                    child.kill()
                except ProcessLookupError:
                    pass
                child.wait()

    return guarded(spawn)
