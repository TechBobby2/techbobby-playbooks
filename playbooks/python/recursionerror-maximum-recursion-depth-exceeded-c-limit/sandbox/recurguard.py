"""Which recursion limit fired, and what the thread's stack can hold.

    python3 recurguard.py [--json] [--message TEXT]

CPython 3.12 and 3.13 on x86-64 have two counters: the Python frame limit set by
sys.setrecursionlimit() (default 1000) and a fixed C-call limit, C_RECURSION_LIMIT
(10000 here; Py_C_RECURSION_LIMIT in 3.13). The C limit is the one behind
"while getting the repr of an object", "while decoding a JSON array from a unicode
string" and "while pickling an object"; a RecursionError with the same prefix and
any other suffix is a C caller outside that map and classifies as c-call-other.
Some C-to-Python re-entry recursion passes no suffix at all; when the message has no suffix and
failure_depth(exc) is more than 10 below sys.getrecursionlimit(), the fixed C
limit fired and classify() returns c-call-no-suffix. Neither counter measures the
real thread stack; a thread created with a smaller stack can take SIGSEGV before
the C counter reaches zero. REPR_LIST_BYTES_PER_LEVEL and RESERVE_LEVELS are
measured for repr() of a plain nested list on this host's release build only and
are not portable across builds or custom __repr__. That estimate also does not
cover mixed C/Python recursion with large stack frames: a self-recursive
sorted(key=...) call can take SIGSEGV at a 2 MiB thread stack and even on the
8 MiB main thread at a raised Python limit. sys.setrecursionlimit() moves the
Python frame limit only: it does not bound C recursion or grow the stack.
Python 3.14 replaces the fixed counter with a check of the real stack depth and
reports "Stack overflow (used ... kB)" (documented, not measured here).
"""
from __future__ import annotations

import argparse
import json
import resource
import sys
import threading
from typing import Any

C_LIMIT_X86_64 = 10000
REPR_LIST_BYTES_PER_LEVEL = 192
RESERVE_LEVELS = 30

PREFIX = "maximum recursion depth exceeded"

CAUSE_BY_SUFFIX = (
    ("while getting the repr of an object", "repr-call"),
    ("while getting the str of an object", "str-call"),
    ("while decoding a JSON object from a unicode string", "json-decode-object"),
    ("while decoding a JSON array from a unicode string", "json-decode-array"),
    ("while encoding a JSON object", "json-encode"),
    ("while pickling an object", "pickle"),
)

ADVICE = {
    "limit-too-low": "the new limit is at or below the current depth: call setrecursionlimit "
                     "from shallow code, not inside the recursion",
    "python-frames": "the Python call depth reached sys.getrecursionlimit(): cut the depth or "
                     "raise the limit; raising it does not bound C recursion or grow the stack",
    "repr-call": "a repr() chain reached the fixed C limit: make __repr__ iterative or cap "
                 "the depth before formatting",
    "str-call": "a __str__ chain reached the C limit: make __str__ iterative",
    "json-decode-object": "json.loads() nesting reached the C limit: cap the nesting before "
                          "parsing or decode iteratively",
    "json-decode-array": "json.loads() nesting reached the C limit: cap the nesting before "
                         "parsing or decode iteratively",
    "json-encode": "json.dumps() nesting reached the C limit: cap the depth before encoding",
    "pickle": "pickle.dumps() reached the C limit at half the depth of repr(): store an "
              "iterative structure",
    "c-call-other": "a C caller outside the named map reached the fixed C limit: cap the "
                    "input depth or make the traversal iterative; the Python limit cannot "
                    "move it",
    "c-call-no-suffix": "a C caller that passes no suffix reached the fixed C limit (failure "
                       "depth well below the Python limit): cap the input depth or make "
                       "the traversal iterative; the Python limit cannot move it",
    "not-recursion": "not a RecursionError",
}


def failure_depth(exc: BaseException) -> int | None:
    """Python frames on the stack at the deepest frame the exception passed through.

    Counts the exception's traceback frames plus the frames below them. None when the
    exception was never raised (no traceback), so a message-only RecursionError
    cannot be told from a Python-limit stop.
    """
    tb = exc.__traceback__
    if tb is None:
        return None
    depth, frame = 0, tb.tb_frame.f_back
    while tb is not None:
        depth, tb = depth + 1, tb.tb_next
    while frame is not None:
        depth, frame = depth + 1, frame.f_back
    return depth


def classify(exc: BaseException) -> str:
    """Return the cause named by a RecursionError's message suffix.

    A suffix outside CAUSE_BY_SUFFIX is c-call-other, because the fixed C counter is
    the one that appends a caller. With no suffix, a failure_depth(exc) more than 10
    below sys.getrecursionlimit() is a C caller that passed no suffix
    (c-call-no-suffix); otherwise the Python frame limit fired.
    """
    if not isinstance(exc, RecursionError):
        return "not-recursion"
    message = str(exc)
    if "the limit is too low" in message:
        return "limit-too-low"
    for suffix, cause in CAUSE_BY_SUFFIX:
        if suffix in message:
            return cause
    if message.startswith(PREFIX) and message[len(PREFIX):].strip():
        return "c-call-other"
    depth = failure_depth(exc)
    if depth is not None and depth < sys.getrecursionlimit() - 10:
        return "c-call-no-suffix"
    return "python-frames"


def depth_now() -> int:
    """Number of Python frames from the caller to the bottom of this thread's stack."""
    depth = 0
    frame = sys._getframe(1)
    while frame is not None:
        depth += 1
        frame = frame.f_back
    return depth


def repr_list_estimate(thread_stack_bytes: int | None = None) -> dict[str, Any]:
    """Empirical depth ceiling for repr() of a plain nested list on this thread's stack.

    This host's plain-container measurement only: the bytes per level below are not
    portable across builds or a custom __repr__. With no argument it reads
    threading.stack_size(); 0 means the soft RLIMIT_STACK of the main thread.
    """
    chosen = thread_stack_bytes
    if chosen is None:
        chosen = threading.stack_size()
        if chosen == 0:
            soft, _hard = resource.getrlimit(resource.RLIMIT_STACK)
            chosen = 8 * 1024 * 1024 if soft == resource.RLIM_INFINITY else soft
    depth_estimate = max(0, chosen // REPR_LIST_BYTES_PER_LEVEL - RESERVE_LEVELS)
    return {
        "stack_bytes": chosen,
        "repr_list_depth_estimate": depth_estimate,
        "c_limit": C_LIMIT_X86_64,
        "reaches_c_limit_estimate": depth_estimate >= C_LIMIT_X86_64,
        "stack_for_c_limit_bytes_estimate":
            (C_LIMIT_X86_64 + RESERVE_LEVELS) * REPR_LIST_BYTES_PER_LEVEL,
    }


def limit_effect(requested: int, thread_stack_bytes: int | None = None) -> dict[str, Any]:
    """What sys.setrecursionlimit(requested) does and does not make safe.

    It moves the Python frame limit only. It does not move the fixed C-call limit
    and does not grow the thread stack, so repr(), json.loads(), json.dumps() and
    pickle.dumps() still hit their C limit or crash at the same depth. Bound C
    recursion with an input depth cap, an iterative traversal or a larger thread
    stack (threading.stack_size()), not with this value.
    """
    estimate = repr_list_estimate(thread_stack_bytes)
    return {
        "requested_python_limit": requested,
        "bounds_python_frames": True,
        "bounds_c_recursion": False,
        "repr_list_depth_estimate": estimate["repr_list_depth_estimate"],
        "c_limit": estimate["c_limit"],
        "fix_c_recursion_by": "input depth cap, iterative traversal, or a larger thread stack",
    }


def diagnose(exc: BaseException) -> dict[str, Any]:
    """A JSON-serialisable report for one RecursionError."""
    cause = classify(exc)
    estimate = repr_list_estimate()
    return {
        "cause": cause,
        "message": str(exc),
        "python_limit": sys.getrecursionlimit(),
        "failure_depth": failure_depth(exc),
        "python_depth": depth_now(),
        "stack_bytes": estimate["stack_bytes"],
        "repr_list_depth_estimate": estimate["repr_list_depth_estimate"],
        "c_limit": estimate["c_limit"],
        "reaches_c_limit_estimate": estimate["reaches_c_limit_estimate"],
        "advice": ADVICE[cause],
    }


def explain(exc: BaseException) -> str:
    """One log line: cause, failure depth against limit, stack, and the first change."""
    report = diagnose(exc)
    depth = report["failure_depth"] if report["failure_depth"] is not None \
        else report["python_depth"]
    return (f"RecursionError [{report['cause']}] python {depth}/"
            f"{report['python_limit']} stack {report['stack_bytes'] // 1024} KiB "
            f"plain-repr {report['repr_list_depth_estimate']}: {report['advice']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RecursionError triage for this process")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--message", default="maximum recursion depth exceeded",
                        help="exception message to classify")
    args = parser.parse_args(argv)
    report = diagnose(RecursionError(args.message))
    report["headroom"] = report["python_limit"] - report["python_depth"]
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(f"python limit {report['python_limit']}, depth now {report['python_depth']}, "
              f"headroom {report['headroom']}")
        print(f"stack {report['stack_bytes'] // 1024} KiB -> plain-repr depth estimate "
              f"{report['repr_list_depth_estimate']} (C limit {report['c_limit']})")
        print(f"cause: {report['cause']} - {report['advice']}")
    return 0 if report["headroom"] >= 50 else 1


if __name__ == "__main__":
    sys.exit(main())
