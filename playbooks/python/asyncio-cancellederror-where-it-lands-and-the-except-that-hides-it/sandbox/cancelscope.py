#!/usr/bin/env python3
"""cancelscope.py - name the gate behind asyncio.CancelledError, and the next change.

Standard library only: reads a traceback or log line (CancelledError, TimeoutError,
"Task was destroyed but it is pending!", "unhandled errors in a TaskGroup"), takes what the
task reported (cancelled(), cancelling(), whether the coroutine returned, whether the handler
re-raised, and which helper was used) and maps that state to one gate and one action.
CancelledError is a BaseException raised into the coroutine at its next suspending await; a
coroutine that catches it and returns a value leaves task.cancelled() False and
task.cancelling() at 1, which is the swallowed-cancel gate. asyncio.timeout() converts the
CancelledError it caused into TimeoutError only when cancelling() is back at the count it
saved on entry, so a body that catches CancelledError inside the block turns
timeout-swallowed.

Limits: gate() and explain() read the flags the caller passes and never inspect a Task, so
a flag passed wrongly gives a wrong gate. from_task(task) fills cancelled, cancelling and
returned from a finished Task; scope (the helper around the await) and reraised (whether the
handler re-raised) are not recorded on a Task and stay the caller's to pass. The gates were
measured on one host, CPython 3.12.16 on Linux with the default event loop; Python 3.13
(where uncancel() can rescind a pending cancel), uvloop, Trio, Windows, macOS, free-threaded
builds and production load were not run.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys

KINDS = ("CANCELLED", "TIMEOUT", "GROUP", "PENDING_DESTROYED")

SCOPES = ("timeout", "wait_for", "shield", "gather", "gather-child", "taskgroup")

GATES = {
    "unhandled-cancel": (
        "a CancelledError reached a caller that did not expect it. On a shutdown path replace "
        "`await task` with `await asyncio.gather(task, return_exceptions=True)` and re-raise any "
        "item that is an Exception; a bare try/except asyncio.CancelledError also works, but it "
        "swallows your own caller's cancel as well; if you cancelled the task on purpose, "
        "catching CancelledError is the confirmation, not a failure"),
    "reraised-cancel": (
        "the handler caught CancelledError, cleaned up and re-raised: cleanup ran, the task "
        "is marked cancelled and cancelling() is 1. Nothing to change"),
    "swallowed-cancel": (
        "the coroutine caught CancelledError and returned a value: task.cancelled() is False "
        "and task.cancelling() is still 1, so the caller cannot tell it was cancelled. "
        "Re-raise after cleanup; call task.uncancel() before returning only when you really "
        "own the cancel request"),
    "uncancel-kept": (
        "task.uncancel() brought the count to 0 and the task returned normally: cancelling() "
        "is 0 and cancelled() is False. Use uncancel() only inside a block that owns the "
        "cancel request, as asyncio.timeout() and TaskGroup do"),
    "timeout-elapsed": (
        "the asyncio.timeout() or wait_for() deadline fired and the CancelledError it caused "
        "was converted into TimeoutError: the inner await was cancelled and cancelling() is "
        "back at 0. Catch TimeoutError outside the context manager"),
    "timeout-swallowed": (
        "the timeout fired, but the body caught CancelledError and returned: TimeoutError was "
        "never raised and cancelling() is 0. Do not catch CancelledError inside asyncio."
        "timeout(); let it reach __aexit__ so it can raise TimeoutError"),
    "wait-for-late-result": (
        "wait_for() timed out, but the inner coroutine suppressed CancelledError and returned "
        "a value: wait_for() returns that value instead of raising TimeoutError. Re-raise "
        "CancelledError in the inner coroutine after cleanup"),
    "shield-orphan": (
        "the outer task was cancelled while awaiting asyncio.shield(inner): the outer got "
        "CancelledError, the inner was not cancelled and keeps running. Keep a reference to "
        "the inner task and, in the except asyncio.CancelledError handler, await "
        "asyncio.shield(inner_task) and re-raise: a plain await inner_task loses the inner to "
        "a second cancel. Or cancel it in a finally block"),
    "gather-children-cancelled": (
        "gather() itself was cancelled: every unfinished child was cancelled too. This is the "
        "outer cancel path and the children end with cancelled() True"),
    "gather-propagated": (
        "one gathered child raised CancelledError: gather() propagates CancelledError to its "
        "awaiter and does NOT cancel the other children. Track children yourself or use "
        "TaskGroup, which cancels siblings"),
    "group-exception": (
        "a TaskGroup child failed with another exception: the remaining children were "
        "cancelled and the group raised ExceptionGroup('unhandled errors in a TaskGroup'). "
        "Handle the ExceptionGroup; the siblings were already cancelled"),
    "destroyed-pending": (
        "'Task was destroyed but it is pending!': a pending task was garbage collected "
        "because nothing held a strong reference. Keep every create_task() result in a set "
        "or dict until it completes"),
    "other": "not one of the cancellation family",
}

SAMPLES = (
    ("asyncio.exceptions.CancelledError", {}),
    ("asyncio.exceptions.CancelledError", {"returned": True, "cancelled": False, "cancelling": 1}),
    ("TimeoutError", {}),
    ("Task was destroyed but it is pending!", {}),
)

CANCELLED_RE = re.compile(r"^(?:[\w]+\.)*CancelledError(?::\s?(.*))?$")
TIMEOUT_RE = re.compile(r"^(?:[\w]+\.)*TimeoutError(?::\s?(.*))?$")
GROUP_RE = re.compile(r"^(?:[\w]+\.)*unhandled errors in a TaskGroup \((?P<count>\d+) sub-exceptions?\)$")
GROUP_FULL_RE = re.compile(r"^(?:[\w]+\.)*ExceptionGroup:\s*unhandled errors in a TaskGroup "
                           r"\((?P<count>\d+) sub-exceptions?\)$")
PENDING_TEXT = "Task was destroyed but it is pending!"
TRACEBACK_PIPE_RE = re.compile(r"^(?:\s*\|\s*)+")
LOG_PREFIX_RE = re.compile(r"^(?:(?:CRITICAL|ERROR|WARNING|INFO|DEBUG):[\w.]+:\s*)+")


class PendingDestroyed(BaseException):
    """A Task was garbage collected while still pending (Task.__del__ logged it)."""


def from_text(text: str) -> BaseException:
    """Rebuild the exception a traceback or log line names.

    Accepts 'asyncio.exceptions.CancelledError', 'asyncio.CancelledError: message' and
    'CancelledError'; TimeoutError (also asyncio.TimeoutError); the warning line 'Task was
    destroyed but it is pending!'; and 'unhandled errors in a TaskGroup (N sub-exceptions)'
    or 'ExceptionGroup: unhandled errors in a TaskGroup (N sub-exception)'.
    A traceback box prefix ('  | ') and a logging prefix ('ERROR:asyncio:') are stripped
    first, so the lines a real traceback and the asyncio logger print read the same as the
    bare message. Anything else raises ValueError.
    """
    stripped = text.strip()
    while True:
        match = TRACEBACK_PIPE_RE.match(stripped) or LOG_PREFIX_RE.match(stripped)
        if not match:
            break
        stripped = stripped[match.end():].strip()
    if stripped == PENDING_TEXT or stripped.endswith(": " + PENDING_TEXT):
        return PendingDestroyed(PENDING_TEXT)
    match = CANCELLED_RE.match(stripped)
    if match:
        message = match.group(1) or ""
        return asyncio.CancelledError(message) if message else asyncio.CancelledError()
    match = TIMEOUT_RE.match(stripped)
    if match:
        message = match.group(1) or ""
        return TimeoutError(message) if message else TimeoutError()
    for pattern in (GROUP_RE, GROUP_FULL_RE):
        match = pattern.match(stripped)
        if match:
            count = int(match.group("count"))
            return ExceptionGroup("unhandled errors in a TaskGroup",
                                  [ValueError("sub-exception") for _ in range(count)])
    raise ValueError(f"not a cancellation line: {text!r}")


def kind_of(exc: BaseException) -> str:
    """CANCELLED, TIMEOUT, GROUP, PENDING_DESTROYED or OTHER."""
    if isinstance(exc, PendingDestroyed):
        return "PENDING_DESTROYED"
    if isinstance(exc, asyncio.CancelledError):
        return "CANCELLED"
    if isinstance(exc, TimeoutError):
        return "TIMEOUT"
    if isinstance(exc, BaseExceptionGroup):
        return "GROUP"
    return "OTHER"


def read_state(state: dict | None = None) -> dict:
    """Normalise what the task reported: cancelled, cancelling, returned, reraised, scope."""
    given = dict(state or {})
    return {
        "cancelled": given.get("cancelled"),
        "cancelling": int(given.get("cancelling") or 0),
        "returned": bool(given.get("returned", False)),
        "reraised": bool(given.get("reraised", False)),
        "scope": str(given.get("scope") or ""),
    }


def from_task(task, scope: str = "", reraised: bool | None = None) -> dict:
    """Read cancelled, cancelling and returned from a finished asyncio.Task or Future.

    Pass the result as the state of gate() or explain() instead of typing the flags out:

        state = cancelscope.from_task(task)
        cancelscope.explain(exc, state)

    cancelled is task.cancelled(); cancelling is task.cancelling() (0 for a plain Future);
    returned is True when the task finished without an exception or a cancellation.
    The task must be done: a pending task raises ValueError because none of the three answers
    is final yet, and the exception that ended the task is not known until it is awaited.
    Two inputs cannot be read from a Task and stay the caller's: scope names the helper
    around the await (timeout, wait_for, shield, gather, gather-child, taskgroup), and
    reraised says whether the handler re-raised. A coroutine that raised CancelledError of
    its own accord reads the same as one that was cancelled, and a task that returned
    without ever being cancelled reads cancelled False, cancelling 0, returned True, the
    same state as an uncancel-kept one: a Task does not record whether a cancel was ever
    requested.
    """
    if not callable(getattr(task, "done", None)):
        raise TypeError("from_task() expects an asyncio.Task or Future")
    if not task.done():
        raise ValueError("the task is still pending; await it before reading its final state")
    cancelled = bool(task.cancelled())
    cancelling = int(task.cancelling()) if hasattr(task, "cancelling") else 0
    returned = False
    if not cancelled:
        try:
            returned = task.exception() is None
        except asyncio.CancelledError:
            cancelled = True
            returned = False
    state = {"cancelled": cancelled, "cancelling": cancelling, "returned": returned,
             "scope": str(scope or "")}
    if reraised is not None:
        state["reraised"] = bool(reraised)
    return state


def gate(exc: BaseException, state: dict | None = None) -> str:
    """The gate label for an exception plus what the task reported.

    Any BaseException is accepted and never raised for: KeyboardInterrupt and other
    exceptions land on 'other'. 'returned' is True when the coroutine returned a value
    (so task.cancelled() is False); 'reraised' is True when the handler re-raised; 'scope'
    names a helper: timeout, wait_for, shield, gather, gather-child or taskgroup.

    The state is the caller's report: the module does not see the Task, so a wrong flag
    gives a wrong gate. from_task(task) builds cancelled, cancelling and returned from a
    finished Task; scope and reraised still come from the caller.
    """
    reported = read_state(state)
    kind = kind_of(exc)
    if kind == "PENDING_DESTROYED":
        return "destroyed-pending"
    if kind == "GROUP":
        return "group-exception"
    if kind == "TIMEOUT":
        return "timeout-elapsed"
    if kind != "CANCELLED":
        return "other"
    if reported["returned"]:
        if reported["scope"] == "timeout":
            return "timeout-swallowed"
        if reported["scope"] == "wait_for":
            return "wait-for-late-result"
        if reported["cancelling"] == 0:
            return "uncancel-kept"
        return "swallowed-cancel"
    if reported["scope"] == "shield":
        return "shield-orphan"
    if reported["scope"] == "gather":
        return "gather-children-cancelled"
    if reported["scope"] == "gather-child":
        return "gather-propagated"
    if reported["reraised"]:
        return "reraised-cancel"
    return "unhandled-cancel"


def explain(exc: BaseException, state: dict | None = None) -> dict:
    """The kind, gate, normalised task state and the next change; never raises for an exception."""
    reported = read_state(state)
    kind = kind_of(exc)
    label = gate(exc, reported)
    return {
        "class": type(exc).__name__,
        "kind": kind,
        "message": " ".join(str(exc).split()),
        "gate": label,
        "action": GATES[label],
        "cancelled": reported["cancelled"],
        "cancelling": reported["cancelling"],
        "returned": reported["returned"],
        "reraised": reported["reraised"],
        "scope": reported["scope"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Name the gate behind asyncio.CancelledError.")
    parser.add_argument("--text", help="a CancelledError/TimeoutError line, the Task was "
                                       "destroyed warning, or an unhandled errors in a "
                                       "TaskGroup line")
    parser.add_argument("--cancelled", choices=["yes", "no"],
                        help="task.cancelled() after the task finished")
    parser.add_argument("--cancelling", type=int, default=0,
                        help="task.cancelling() after the task finished")
    parser.add_argument("--returned", action="store_true",
                        help="the coroutine returned a value instead of raising")
    parser.add_argument("--reraised", action="store_true",
                        help="the handler caught CancelledError and re-raised it")
    parser.add_argument("--scope", choices=SCOPES, default="",
                        help="the helper around the await, if any")
    parser.add_argument("--json", action="store_true", help="print one JSON dictionary")
    args = parser.parse_args(argv)
    if args.text:
        try:
            exc = from_text(args.text)
        except ValueError as bad:
            print(str(bad), file=sys.stderr)
            return 2
        state = {
            "cancelled": {"yes": True, "no": False}.get(args.cancelled),
            "cancelling": args.cancelling,
            "returned": args.returned,
            "reraised": args.reraised,
            "scope": args.scope,
        }
        record = explain(exc, state)
        if args.json:
            print(json.dumps(record, ensure_ascii=False, sort_keys=True))
        else:
            print(f"{record['kind']}: gate {record['gate']} - {record['action']}")
        return 0
    for sample, state in SAMPLES:
        record = explain(from_text(sample), state)
        print(f"{record['kind']}: gate {record['gate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
