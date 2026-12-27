"""sandbox/cancelscope.py: from_text, kind_of, read_state, gate, explain and the CLI."""
from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys

import cancelscope

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
CANCELLED = "asyncio.exceptions.CancelledError"


def test_constants():
    assert cancelscope.KINDS == ("CANCELLED", "TIMEOUT", "GROUP", "PENDING_DESTROYED")
    assert cancelscope.SCOPES == ("timeout", "wait_for", "shield", "gather", "gather-child",
                                  "taskgroup")
    assert len(cancelscope.GATES) == 13 and len(cancelscope.SAMPLES) == 4
    for gate in ("unhandled-cancel", "swallowed-cancel", "reraised-cancel", "uncancel-kept",
                 "timeout-elapsed", "timeout-swallowed", "wait-for-late-result",
                 "shield-orphan", "gather-children-cancelled", "gather-propagated",
                 "group-exception", "destroyed-pending", "other"):
        assert gate in cancelscope.GATES


def test_from_text_and_kind_of():
    exc = cancelscope.from_text(CANCELLED)
    assert isinstance(exc, asyncio.CancelledError) and str(exc) == ""
    assert cancelscope.kind_of(exc) == "CANCELLED"
    named = cancelscope.from_text("asyncio.CancelledError: draining")
    assert str(named) == "draining" and named.args == ("draining",)
    assert cancelscope.kind_of(cancelscope.from_text("asyncio.exceptions.CancelledError: x")) \
        == "CANCELLED"
    assert cancelscope.kind_of(cancelscope.from_text("CancelledError")) == "CANCELLED"
    timeout = cancelscope.from_text("TimeoutError")
    assert isinstance(timeout, TimeoutError) and cancelscope.kind_of(timeout) == "TIMEOUT"
    assert cancelscope.kind_of(cancelscope.from_text("asyncio.TimeoutError: boom")) == "TIMEOUT"
    warning = cancelscope.from_text("Task was destroyed but it is pending!")
    assert isinstance(warning, cancelscope.PendingDestroyed)
    assert cancelscope.kind_of(warning) == "PENDING_DESTROYED"
    group = cancelscope.from_text("unhandled errors in a TaskGroup (2 sub-exceptions)")
    assert isinstance(group, ExceptionGroup) and len(group.exceptions) == 2
    assert cancelscope.kind_of(group) == "GROUP"
    assert str(group) == "unhandled errors in a TaskGroup (2 sub-exceptions)"
    try:
        cancelscope.from_text("hello")
    except ValueError as bad:
        assert "not a cancellation line" in str(bad)
    else:
        raise AssertionError("a line without a cancellation name must raise ValueError")


def test_read_state_and_gate():
    assert cancelscope.read_state(None) == {"cancelled": None, "cancelling": 0,
                                            "returned": False, "reraised": False, "scope": ""}
    state = cancelscope.read_state({"cancelled": False, "cancelling": 1, "returned": True})
    assert state["cancelling"] == 1 and state["returned"] is True
    exc = cancelscope.from_text(CANCELLED)
    assert cancelscope.gate(exc) == "unhandled-cancel"
    assert cancelscope.gate(exc, {"cancelled": True, "cancelling": 1, "reraised": True}) \
        == "reraised-cancel"
    assert cancelscope.gate(exc, {"cancelled": False, "cancelling": 1, "returned": True}) \
        == "swallowed-cancel"
    assert cancelscope.gate(exc, {"cancelled": False, "cancelling": 0, "returned": True}) \
        == "uncancel-kept"
    assert cancelscope.gate(exc, {"returned": True, "cancelling": 0, "scope": "timeout"}) \
        == "timeout-swallowed"
    assert cancelscope.gate(exc, {"returned": True, "cancelling": 0, "scope": "wait_for"}) \
        == "wait-for-late-result"
    assert cancelscope.gate(exc, {"scope": "shield"}) == "shield-orphan"
    assert cancelscope.gate(exc, {"scope": "gather"}) == "gather-children-cancelled"
    assert cancelscope.gate(exc, {"scope": "gather-child"}) == "gather-propagated"
    assert cancelscope.gate(TimeoutError()) == "timeout-elapsed"
    assert cancelscope.gate(cancelscope.from_text("unhandled errors in a TaskGroup "
                                                  "(1 sub-exception)")) == "group-exception"
    assert cancelscope.gate(cancelscope.from_text("Task was destroyed but it is pending!")) \
        == "destroyed-pending"
    assert cancelscope.gate(KeyboardInterrupt()) == "other"
    assert cancelscope.gate(ValueError("x")) == "other"


def test_explain_never_raises_and_reports_state():
    record = cancelscope.explain(asyncio.CancelledError("draining"),
                                 {"cancelled": False, "cancelling": 1, "returned": True})
    assert record["class"] == "CancelledError" and record["kind"] == "CANCELLED"
    assert record["message"] == "draining" and record["gate"] == "swallowed-cancel"
    assert record["cancelled"] is False and record["cancelling"] == 1
    assert record["returned"] is True and record["reraised"] is False
    assert record["action"] == cancelscope.GATES["swallowed-cancel"]
    other = cancelscope.explain(KeyboardInterrupt())
    assert other["gate"] == "other" and other["kind"] == "OTHER"
    pending = cancelscope.explain(cancelscope.from_text("Task was destroyed but it is pending!"))
    assert pending["gate"] == "destroyed-pending"


def test_cli():
    plain = subprocess.run([sys.executable, "cancelscope.py"], cwd=SANDBOX, capture_output=True,
                           text=True, timeout=30)
    assert plain.returncode == 0
    assert plain.stdout.strip().splitlines() == [
        "CANCELLED: gate unhandled-cancel",
        "CANCELLED: gate swallowed-cancel",
        "TIMEOUT: gate timeout-elapsed",
        "PENDING_DESTROYED: gate destroyed-pending",
    ]
    swallowed = subprocess.run([sys.executable, "cancelscope.py", "--text", CANCELLED,
                                "--cancelled", "no", "--cancelling", "1", "--returned"],
                               cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    assert swallowed.returncode == 0
    assert swallowed.stdout.startswith("CANCELLED: gate swallowed-cancel - ")
    as_json = subprocess.run([sys.executable, "cancelscope.py", "--json", "--text",
                              "asyncio.exceptions.CancelledError: draining", "--cancelled", "no",
                              "--cancelling", "1", "--returned"], cwd=SANDBOX,
                             capture_output=True, text=True, timeout=30)
    payload = json.loads(as_json.stdout)
    assert payload["gate"] == "swallowed-cancel" and payload["message"] == "draining"
    assert payload["cancelled"] is False and payload["cancelling"] == 1
    shield = subprocess.run([sys.executable, "cancelscope.py", "--text", CANCELLED, "--scope",
                             "shield", "--cancelled", "yes", "--cancelling", "1"], cwd=SANDBOX,
                            capture_output=True, text=True, timeout=30)
    assert shield.stdout.startswith("CANCELLED: gate shield-orphan - ")
    group = subprocess.run([sys.executable, "cancelscope.py", "--text",
                            "unhandled errors in a TaskGroup (1 sub-exception)"], cwd=SANDBOX,
                           capture_output=True, text=True, timeout=30)
    assert group.stdout.startswith("GROUP: gate group-exception - ")
    bad = subprocess.run([sys.executable, "cancelscope.py", "--text", "hello"], cwd=SANDBOX,
                         capture_output=True, text=True, timeout=30)
    assert bad.returncode == 2 and "not a cancellation line" in bad.stderr
    assert cancelscope.main(["--text", "hello"]) == 2


def test_from_task_reads_finished_tasks():
    async def scenarios():
        out = {}

        async def sleeper():
            await asyncio.sleep(10)

        task = asyncio.create_task(sleeper())
        await asyncio.sleep(0.01)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        out["cancelled"] = cancelscope.from_task(task)

        async def swallower():
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                return "swallowed"

        task = asyncio.create_task(swallower())
        await asyncio.sleep(0.01)
        task.cancel()
        assert await task == "swallowed"
        out["swallowed"] = cancelscope.from_task(task)

        async def uncanceller():
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                asyncio.current_task().uncancel()
                return "uncancelled"

        task = asyncio.create_task(uncanceller())
        await asyncio.sleep(0.01)
        task.cancel()
        assert await task == "uncancelled"
        out["uncancelled"] = cancelscope.from_task(task)

        async def boom():
            raise ValueError("boom")

        task = asyncio.create_task(boom())
        try:
            await task
        except ValueError:
            pass
        out["failed"] = cancelscope.from_task(task)
        out["failed_exc"] = task.exception()
        return out

    out = asyncio.run(scenarios())
    assert out["cancelled"] == {"cancelled": True, "cancelling": 1, "returned": False,
                                "scope": ""}
    assert out["swallowed"] == {"cancelled": False, "cancelling": 1, "returned": True,
                                "scope": ""}
    assert out["uncancelled"] == {"cancelled": False, "cancelling": 0, "returned": True,
                                  "scope": ""}
    assert out["failed"] == {"cancelled": False, "cancelling": 0, "returned": False,
                             "scope": ""}
    exc = asyncio.CancelledError()
    assert cancelscope.gate(exc, out["cancelled"]) == "unhandled-cancel"
    assert cancelscope.gate(exc, out["swallowed"]) == "swallowed-cancel"
    assert cancelscope.gate(exc, out["uncancelled"]) == "uncancel-kept"
    assert cancelscope.gate(out["failed_exc"], out["failed"]) == "other"


def test_from_task_pending_future_and_arguments():
    async def scenarios():
        out = {}

        async def sleeper():
            await asyncio.sleep(10)

        task = asyncio.create_task(sleeper())
        await asyncio.sleep(0.01)
        try:
            cancelscope.from_task(task)
        except ValueError as bad:
            out["pending"] = str(bad)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        out["shield_state"] = cancelscope.from_task(task, scope="shield", reraised=True)
        future = asyncio.get_running_loop().create_future()
        future.set_result("value")
        out["future_done"] = cancelscope.from_task(future)
        future = asyncio.get_running_loop().create_future()
        future.cancel()
        out["future_cancel"] = cancelscope.from_task(future)
        return out

    out = asyncio.run(scenarios())
    assert "pending" in out["pending"] and "await it" in out["pending"]
    assert out["shield_state"] == {"cancelled": True, "cancelling": 1, "returned": False,
                                   "scope": "shield", "reraised": True}
    assert out["future_done"] == {"cancelled": False, "cancelling": 0, "returned": True,
                                  "scope": ""}
    assert out["future_cancel"] == {"cancelled": True, "cancelling": 0, "returned": False,
                                    "scope": ""}
    for bad in (None, 42, "task", object()):
        try:
            cancelscope.from_task(bad)
        except TypeError as error:
            assert "asyncio.Task or Future" in str(error)
        else:
            raise AssertionError(f"from_task({bad!r}) must raise TypeError")


def test_gate_edges_reraise_uncancel_group_and_shield():
    exc = asyncio.CancelledError("draining")
    # A re-raise after cleanup: cancelled True, cancelling 1, reraised True.
    assert cancelscope.gate(exc, {"cancelled": True, "cancelling": 1, "reraised": True}) \
        == "reraised-cancel"
    # A cancelled task that re-raised after uncancel(): count 0 does not change the gate.
    assert cancelscope.gate(exc, {"cancelled": True, "cancelling": 0, "reraised": True}) \
        == "reraised-cancel"
    assert cancelscope.gate(exc, {"cancelled": True, "cancelling": 0}) == "unhandled-cancel"
    # A return with cancelling() 0 is uncancel-kept, unless a timeout scope claims it.
    assert cancelscope.gate(exc, {"returned": True, "cancelling": 0}) == "uncancel-kept"
    assert cancelscope.gate(exc, {"returned": True, "cancelling": 0, "scope": "timeout"}) \
        == "timeout-swallowed"
    # scope only decides a propagated CancelledError; a returned coroutine under shield
    # falls back to the returned branch.
    assert cancelscope.gate(exc, {"returned": True, "cancelling": 1, "scope": "shield"}) \
        == "swallowed-cancel"
    assert cancelscope.gate(exc, {"returned": False, "cancelling": 1, "scope": "shield"}) \
        == "shield-orphan"
    # An ExceptionGroup keeps its family whatever the state says.
    group = ExceptionGroup("unhandled errors in a TaskGroup", [ValueError("a")])
    assert cancelscope.gate(group, {"returned": True, "cancelling": 0}) == "group-exception"
    nested = BaseExceptionGroup("outer", [group, asyncio.CancelledError()])
    assert cancelscope.kind_of(nested) == "GROUP"
    assert cancelscope.gate(nested) == "group-exception"
    # TimeoutError and PendingDestroyed ignore the state flags.
    assert cancelscope.gate(TimeoutError(), {"returned": True, "scope": "timeout"}) \
        == "timeout-elapsed"
    pending = cancelscope.from_text("boom: Task was destroyed but it is pending!")
    assert isinstance(pending, cancelscope.PendingDestroyed)
    assert cancelscope.gate(pending, {"cancelled": True}) == "destroyed-pending"
    assert isinstance(cancelscope.PendingDestroyed(), BaseException)
    # explain() accepts odd state values without raising.
    record = cancelscope.explain(ValueError("x"), {"cancelling": "2", "scope": 7})
    assert record["gate"] == "other" and record["cancelling"] == 2 and record["scope"] == "7"


def test_from_text_reads_traceback_and_log_prefixes():
    boxed = cancelscope.from_text(
        "  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)")
    assert isinstance(boxed, ExceptionGroup) and len(boxed.exceptions) == 1
    assert cancelscope.kind_of(boxed) == "GROUP"
    assert cancelscope.gate(boxed) == "group-exception"
    deeper = cancelscope.from_text(
        "    | ExceptionGroup: unhandled errors in a TaskGroup (2 sub-exceptions)")
    assert isinstance(deeper, ExceptionGroup) and len(deeper.exceptions) == 2
    logged = cancelscope.from_text("ERROR:asyncio:Task was destroyed but it is pending!")
    assert isinstance(logged, cancelscope.PendingDestroyed)
    assert str(logged) == "Task was destroyed but it is pending!"
    assert cancelscope.gate(logged) == "destroyed-pending"
    both = cancelscope.from_text(
        "ERROR:asyncio:  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)")
    assert cancelscope.kind_of(both) == "GROUP"
    warning = cancelscope.from_text("WARNING:asyncio:Task was destroyed but it is pending!")
    assert cancelscope.kind_of(warning) == "PENDING_DESTROYED"
    for line, kind in (("  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)",
                        "GROUP"),
                       ("ERROR:asyncio:Task was destroyed but it is pending!",
                        "PENDING_DESTROYED")):
        done = subprocess.run([sys.executable, "cancelscope.py", "--text", line], cwd=SANDBOX,
                              capture_output=True, text=True, timeout=30)
        assert done.returncode == 0 and done.stdout.startswith(kind + ": gate "), done.stderr


def test_except_star_catches_the_group_the_gate_names():
    caught = []
    try:
        try:
            raise ExceptionGroup("unhandled errors in a TaskGroup",
                                 [ValueError("a"), KeyError("b")])
        except* ValueError as group:
            caught.append(("ValueError", len(group.exceptions)))
    except* KeyError as group:
        caught.append(("KeyError", len(group.exceptions)))
    assert caught == [("ValueError", 1), ("KeyError", 1)]
    assert cancelscope.gate(ExceptionGroup("unhandled errors in a TaskGroup",
                                           [ValueError("a")])) == "group-exception"
