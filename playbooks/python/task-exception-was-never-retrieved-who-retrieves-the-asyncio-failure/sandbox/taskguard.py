"""Keep asyncio task failures visible and attributable.

A task that fails is logged by the event loop only when the task object is freed with its
exception still unretrieved. TaskKeeper holds a strong reference to every task it starts,
reads the outcome in a done callback, removes the task, and hands a failure to on_error;
an exception raised by on_error is logged and contained in the callback. drain() waits for
the remaining tasks with a default timeout of 5 seconds. classify_context() maps a loop
exception-handler context to the message it carries; parse_warning() reads the block the
default handler prints; audit_source() lists create_task(), ensure_future() and gather()
calls whose result is thrown away; report_task_error() is the default on_error.
"""
from __future__ import annotations

import ast
import asyncio
import logging
import re

_LOG = logging.getLogger("taskguard")
UNRETRIEVED_SUFFIX = "exception was never retrieved"
_KNOWN = {
    "Task exception was never retrieved": "task_exception_unretrieved",
    "Task was destroyed but it is pending!": "task_destroyed_pending",
    "unhandled exception during asyncio.run() shutdown": "run_shutdown_unhandled",
}
DISCARDED_CALLS = {"create_task", "ensure_future", "gather"}

_HEADER = re.compile(r"^(?P<owner>[\w.]+) exception was never retrieved$")
_OWNER_LINE = re.compile(r"^(?P<key>future|task): (?P<repr>.+)$")
_NAME = re.compile(r"name='(?P<name>[^']+)'")
_CORO = re.compile(r"coro=<(?P<coro>[^ >]+) done, defined at (?P<where>[^>]+)>")
_EXC = re.compile(r"exception=(?P<exc>.+?)>$")


class TaskKeeper:
    """A strong-reference registry for tasks nobody is going to await."""

    def __init__(self, *, on_error=None, name_prefix: str = "bg-"):
        self._tasks: set[asyncio.Task] = set()
        self._on_error = on_error
        self._prefix = name_prefix
        self._spawned = 0
        self.counts = {"ok": 0, "cancelled": 0, "failed": 0}

    @property
    def pending(self) -> int:
        return len(self._tasks)

    def spawn(self, coro, *, name: str | None = None) -> asyncio.Task:
        self._spawned += 1
        task = asyncio.create_task(coro, name=name or f"{self._prefix}{self._spawned}")
        self._tasks.add(task)
        task.add_done_callback(self._done)
        return task

    def _done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            self.counts["cancelled"] += 1
            return
        exc = task.exception()
        if exc is None:
            self.counts["ok"] += 1
            return
        self.counts["failed"] += 1
        if self._on_error is not None:
            try:
                self._on_error(task, exc)
            except Exception:                  # noqa: BLE001 - a reporter must not break _done
                _LOG.exception("on_error failed for task %s", task.get_name())

    async def drain(self, *, cancel: bool = False, timeout: float | None = 5.0) -> dict:
        before = dict(self.counts)
        tasks = list(self._tasks)
        if cancel:
            for task in tasks:
                task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=timeout)
        return {
            "count": len(tasks),
            "ok": self.counts["ok"] - before["ok"],
            "cancelled": self.counts["cancelled"] - before["cancelled"],
            "failed": self.counts["failed"] - before["failed"],
            "pending": self.pending,
        }


def classify_context(context: dict) -> str:
    """Name the kind of report an exception handler received."""
    message = str(context.get("message") or "")
    if message in _KNOWN:
        return _KNOWN[message]
    if message.endswith(UNRETRIEVED_SUFFIX):
        owner = message[: -len(UNRETRIEVED_SUFFIX)].strip()
        return "task_exception_unretrieved" if owner == "Task" else "future_exception_unretrieved"
    return "other"


def parse_warning(text: str) -> dict | None:
    """Read the first two lines the default handler logs for a freed task or future."""
    lines = [line.rstrip() for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return None
    header = lines[0]
    if header.startswith("unhandled exception during asyncio.run() shutdown"):
        kind = "run_shutdown_unhandled"
    elif header == "Task was destroyed but it is pending!":
        kind = "task_destroyed_pending"
    else:
        match = _HEADER.match(header)
        if not match:
            return None
        owner = match.group("owner")
        kind = "task_exception_unretrieved" if owner == "Task" else "future_exception_unretrieved"
    report = {"kind": kind, "owner_line": lines[1] if len(lines) > 1 else "",
              "name": None, "coro": None, "defined_at": None, "exception": None}
    owner = _OWNER_LINE.match(report["owner_line"])
    if owner:
        body = owner.group("repr")
        name = _NAME.search(body)
        coro = _CORO.search(body)
        exc = _EXC.search(body)
        report["name"] = name.group("name") if name else None
        report["coro"] = coro.group("coro") if coro else None
        report["defined_at"] = coro.group("where") if coro else None
        report["exception"] = exc.group("exc") if exc else None
    return report


def audit_source(source: str) -> list[dict]:
    """List create_task(), ensure_future() and gather() calls whose result is discarded."""
    findings = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)):
            continue
        func = node.value.func
        name = func.attr if isinstance(func, ast.Attribute) else (
            func.id if isinstance(func, ast.Name) else None)
        if name in DISCARDED_CALLS:
            findings.append({"line": node.lineno, "call": name, "reason": "discarded_result"})
    return sorted(findings, key=lambda finding: finding["line"])


def report_task_error(task, exc, *, logger: logging.Logger | None = None) -> None:
    """Default on_error: one ERROR record with the task name and the exception's traceback."""
    log = logger or _LOG
    log.error("task %s failed: %s: %s", task.get_name(), type(exc).__name__, exc,
              exc_info=(type(exc), exc, exc.__traceback__))
