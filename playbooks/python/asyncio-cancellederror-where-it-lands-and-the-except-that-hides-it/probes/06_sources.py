"""Verify every quotation against the saved pages and the saved source lines.

    python3 probes/06_sources.py    # reads sources/ -> results/06_sources.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "06_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ").replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


DOC_QUOTES = [
    {"key": "doc_py_cancelled", "file": "py_asyncio_exceptions.txt",
     "page": "Python 3.12 docs — asyncio.CancelledError",
     "must": "The operation has been cancelled. This exception can be caught to perform "
             "custom operations when asyncio Tasks are cancelled. In almost all situations "
             "the exception must be re-raised.",
     "quote": "The operation has been cancelled. This exception can be caught to perform "
              "custom operations when asyncio Tasks are cancelled. In almost all situations "
              "the exception must be re-raised."},
    {"key": "doc_py_cancelled_base", "file": "py_asyncio_exceptions.txt",
     "page": "Python 3.12 docs — asyncio.CancelledError, changed in 3.8",
     "must": "CancelledError is now a subclass of BaseException rather than Exception.",
     "quote": "CancelledError is now a subclass of BaseException rather than Exception."},
    {"key": "doc_py_timeout_alias", "file": "py_asyncio_exceptions.txt",
     "page": "Python 3.12 docs — asyncio.TimeoutError",
     "must": "A deprecated alias of TimeoutError, raised when the operation has exceeded the "
             "given deadline. Changed in version 3.11: This class was made an alias of "
             "TimeoutError.",
     "quote": "A deprecated alias of TimeoutError, raised when the operation has exceeded the "
              "given deadline. Changed in version 3.11: This class was made an alias of "
              "TimeoutError."},
    {"key": "doc_py_cancel_request", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.cancel()",
     "must": "Request the Task to be cancelled. This arranges for a CancelledError exception "
             "to be thrown into the wrapped coroutine on the next cycle of the event loop.",
     "quote": "Request the Task to be cancelled. This arranges for a CancelledError exception "
              "to be thrown into the wrapped coroutine on the next cycle of the event loop."},
    {"key": "doc_py_cancel_deny", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.cancel(), suppressing the exception",
     "must": "The coroutine then has a chance to clean up or even deny the request by "
             "suppressing the exception with a try … … except CancelledError … finally block.",
     "quote": "The coroutine then has a chance to clean up or even deny the request by "
              "suppressing the exception with a try … … except CancelledError … finally block."},
    {"key": "doc_py_cancel_guarantee", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.cancel(), no guarantee",
     "must": "Therefore, unlike Future.cancel(), Task.cancel() does not guarantee that the "
             "Task will be cancelled, although suppressing cancellation completely is not "
             "common and is actively discouraged.",
     "quote": "Therefore, unlike Future.cancel(), Task.cancel() does not guarantee that the "
              "Task will be cancelled, although suppressing cancellation completely is not "
              "common and is actively discouraged."},
    {"key": "doc_py_uncancel_needed", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.cancel(), suppression needs uncancel()",
     "must": "Should the coroutine nevertheless decide to suppress the cancellation, it needs "
             "to call Task.uncancel() in addition to catching the exception.",
     "quote": "Should the coroutine nevertheless decide to suppress the cancellation, it needs "
              "to call Task.uncancel() in addition to catching the exception."},
    {"key": "doc_py_cancelled_flag", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.cancelled()",
     "must": "Return True if the Task is cancelled. The Task is cancelled when the "
             "cancellation was requested with cancel() and the wrapped coroutine propagated "
             "the CancelledError exception thrown into it.",
     "quote": "Return True if the Task is cancelled. The Task is cancelled when the "
              "cancellation was requested with cancel() and the wrapped coroutine propagated "
              "the CancelledError exception thrown into it."},
    {"key": "doc_py_uncancel", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.uncancel()",
     "must": "Decrement the count of cancellation requests to this Task. Returns the remaining "
             "number of cancellation requests. Note that once execution of a cancelled task "
             "completed, further calls to uncancel() are ineffective.",
     "quote": "Decrement the count of cancellation requests to this Task."},
    {"key": "doc_py_cancelling", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.cancelling()",
     "must": "Return the number of pending cancellation requests to this Task, i.e., the number "
             "of calls to cancel() less the number of uncancel() calls.",
     "quote": "Return the number of pending cancellation requests to this Task, i.e., the number "
              "of calls to cancel() less the number of uncancel() calls."},
    {"key": "doc_py_cancelling_false", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — Task.cancelling() while still executing",
     "must": "Note that if this number is greater than zero but the Task is still executing, "
             "cancelled() will still return False.",
     "quote": "Note that if this number is greater than zero but the Task is still executing, "
              "cancelled() will still return False."},
    {"key": "doc_py_taskgroup", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — TaskGroup",
     "must": "The first time any of the tasks belonging to the group fails with an exception "
             "other than asyncio.CancelledError, the remaining tasks in the group are "
             "cancelled.",
     "quote": "The first time any of the tasks belonging to the group fails with an exception "
              "other than asyncio.CancelledError, the remaining tasks in the group are "
              "cancelled."},
    {"key": "doc_py_timeout_note", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — asyncio.timeout()",
     "must": "The asyncio.timeout() context manager is what transforms the asyncio."
             "CancelledError into a TimeoutError, which means the TimeoutError can only be "
             "caught outside of the context manager.",
     "quote": "The asyncio.timeout() context manager is what transforms the asyncio."
              "CancelledError into a TimeoutError, which means the TimeoutError can only be "
              "caught outside of the context manager."},
    {"key": "doc_py_wait_for", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — asyncio.wait_for()",
     "must": "If a timeout occurs, it cancels the task and raises TimeoutError. To avoid the "
             "task cancellation, wrap it in shield().",
     "quote": "If a timeout occurs, it cancels the task and raises TimeoutError. To avoid the "
              "task cancellation, wrap it in shield()."},
    {"key": "doc_py_wait_for_cancel", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — wait_for(), changed in 3.7",
     "must": "Changed in version 3.7: When aw is cancelled due to a timeout, wait_for waits for "
             "aw to be cancelled. Previously, it raised TimeoutError immediately.",
     "quote": "Changed in version 3.7: When aw is cancelled due to a timeout, wait_for waits for "
              "aw to be cancelled. Previously, it raised TimeoutError immediately."},
    {"key": "doc_py_shield", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — asyncio.shield()",
     "must": "Protect an awaitable object from being cancelled.",
     "quote": "Protect an awaitable object from being cancelled."},
    {"key": "doc_py_shield_outer", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — asyncio.shield(), the caller is still cancelled",
     "must": "except that if the coroutine containing it is cancelled, the Task running in "
             "something() is not cancelled. From the point of view of something(), the "
             "cancellation did not happen.",
     "quote": "except that if the coroutine containing it is cancelled, the Task running in "
              "something() is not cancelled. From the point of view of something(), the "
              "cancellation did not happen."},
    {"key": "doc_py_gather", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — asyncio.gather()",
     "must": "If return_exceptions is False (default), the first raised exception is "
             "immediately propagated to the task that awaits on gather(). Other awaitables in "
             "the aws sequence won't be cancelled and will continue to run.",
     "quote": "If return_exceptions is False (default), the first raised exception is "
              "immediately propagated to the task that awaits on gather(). Other awaitables in "
              "the aws sequence won't be cancelled and will continue to run."},
    {"key": "doc_py_gather_cancel", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — gather(), when gather itself is cancelled",
     "must": "If gather() is cancelled, all submitted awaitables (that have not completed yet) "
             "are also cancelled.",
     "quote": "If gather() is cancelled, all submitted awaitables (that have not completed yet) "
              "are also cancelled."},
    {"key": "doc_py_gather_child", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — gather(), when one child is cancelled",
     "must": "If any Task or Future from the aws sequence is cancelled, it is treated as if it "
             "raised CancelledError – the gather() call is not cancelled in this case.",
     "quote": "If any Task or Future from the aws sequence is cancelled, it is treated as if it "
              "raised CancelledError – the gather() call is not cancelled in this case."},
    {"key": "doc_py_weakref", "file": "py_asyncio_task.txt",
     "page": "Python 3.12 docs — create_task(), keep a reference",
     "must": "The event loop only keeps weak references to tasks. A task that isn't referenced "
             "elsewhere may get garbage collected at any time, even before it's done.",
     "quote": "The event loop only keeps weak references to tasks. A task that isn't referenced "
              "elsewhere may get garbage collected at any time, even before it's done."},
    {"key": "doc_py_call_soon_threadsafe", "file": "py_asyncio_eventloop.txt",
     "page": "Python 3.12 docs — loop.call_soon_threadsafe()",
     "must": "A thread-safe variant of call_soon(). When scheduling callbacks from another "
             "thread, this function must be used, since call_soon() is not thread-safe.",
     "quote": "A thread-safe variant of call_soon(). When scheduling callbacks from another "
              "thread, this function must be used, since call_soon() is not thread-safe."},
    {"key": "doc_cf_cancelled", "file": "py_concurrent_futures.txt",
     "page": "Python 3.12 docs — concurrent.futures.CancelledError",
     "must": "Raised when a future is cancelled.",
     "quote": "Raised when a future is cancelled."},
]

SOURCE_QUOTES = [
    {"key": "src_task_del", "file": "src/Lib_asyncio_tasks.py", "start": 142, "end": 151,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, Task.__del__",
     "must": "'message': 'Task was destroyed but it is pending!'"},
    {"key": "src_task_cancel_doc", "file": "src/Lib_asyncio_tasks.py", "start": 210, "end": 231,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, Task.cancel() docstring",
     "must": "This also increases the task's count of cancellation requests."},
    {"key": "src_task_cancel", "file": "src/Lib_asyncio_tasks.py", "start": 232, "end": 250,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, Task.cancel()",
     "must": "if self._fut_waiter.cancel(msg=msg):"},
    {"key": "src_task_cancelling", "file": "src/Lib_asyncio_tasks.py", "start": 252, "end": 258,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, Task.cancelling()",
     "must": "return self._num_cancels_requested"},
    {"key": "src_task_uncancel", "file": "src/Lib_asyncio_tasks.py", "start": 260, "end": 270,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, Task.uncancel()",
     "must": "self._num_cancels_requested -= 1"},
    {"key": "src_task_step", "file": "src/Lib_asyncio_tasks.py", "start": 291, "end": 299,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, Task.__step()",
     "must": "exc = self._make_cancelled_error()"},
    {"key": "src_task_throw", "file": "src/Lib_asyncio_tasks.py", "start": 308, "end": 327,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, Task.__step_run_and_handle_result()",
     "must": "result = coro.throw(exc)"},
    {"key": "src_gathering_cancel", "file": "src/Lib_asyncio_tasks.py", "start": 716, "end": 728,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, _GatheringFuture.cancel()",
     "must": "for child in self._children:"},
    {"key": "src_gather_doc", "file": "src/Lib_asyncio_tasks.py", "start": 747, "end": 752,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, gather() docstring, Cancellation",
     "must": "the outer Future is *not* cancelled in this case."},
    {"key": "src_gather_results", "file": "src/Lib_asyncio_tasks.py", "start": 797, "end": 820,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, gather(), cancelled child in results",
     "must": "res = exceptions.CancelledError("},
    {"key": "src_shield_doc", "file": "src/Lib_asyncio_tasks.py", "start": 877, "end": 882,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, shield() docstring",
     "must": "still cancelled, so the yield-from expression still raises"},
    {"key": "src_shield_callbacks", "file": "src/Lib_asyncio_tasks.py", "start": 905, "end": 928,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, shield(), inner and outer callbacks",
     "must": "def _outer_done_callback(outer):"},
    {"key": "src_wait_for_doc", "file": "src/Lib_asyncio_tasks.py", "start": 481, "end": 485,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, wait_for() docstring, suppression",
     "must": "If the task suppresses the cancellation and returns a value instead,"},
    {"key": "src_wait_for_impl", "file": "src/Lib_asyncio_tasks.py", "start": 507, "end": 520,
     "page": "CPython 3.12.16, Lib/asyncio/tasks.py, wait_for() body",
     "must": "async with timeouts.timeout(timeout):"},
    {"key": "src_timeout_enter", "file": "src/Lib_asyncio_timeouts.py", "start": 91, "end": 95,
     "page": "CPython 3.12.16, Lib/asyncio/timeouts.py, Timeout.__aenter__()",
     "must": "self._cancelling = self._task.cancelling()"},
    {"key": "src_timeout_exit", "file": "src/Lib_asyncio_timeouts.py", "start": 109, "end": 119,
     "page": "CPython 3.12.16, Lib/asyncio/timeouts.py, Timeout.__aexit__()",
     "must": "if self._task.uncancel() <= self._cancelling and exc_type is exceptions."
             "CancelledError:"},
    {"key": "src_timeout_fire", "file": "src/Lib_asyncio_timeouts.py", "start": 121, "end": 126,
     "page": "CPython 3.12.16, Lib/asyncio/timeouts.py, Timeout._on_timeout()",
     "must": "self._task.cancel()"},
    {"key": "src_taskgroup_doc", "file": "src/Lib_asyncio_taskgroups.py", "start": 22, "end": 27,
     "page": "CPython 3.12.16, Lib/asyncio/taskgroups.py, TaskGroup docstring",
     "must": "Any exceptions other than `asyncio.CancelledError` raised within"},
    {"key": "src_taskgroup_exit", "file": "src/Lib_asyncio_taskgroups.py", "start": 90, "end": 97,
     "page": "CPython 3.12.16, Lib/asyncio/taskgroups.py, TaskGroup._aexit(), uncancel()",
     "must": "if self._parent_task.uncancel() == 0:"},
    {"key": "src_taskgroup_errors", "file": "src/Lib_asyncio_taskgroups.py", "start": 148, "end": 169,
     "page": "CPython 3.12.16, Lib/asyncio/taskgroups.py, TaskGroup._aexit(), ExceptionGroup",
     "must": "'unhandled errors in a TaskGroup',"},
    {"key": "src_taskgroup_abort", "file": "src/Lib_asyncio_taskgroups.py", "start": 211, "end": 232,
     "page": "CPython 3.12.16, Lib/asyncio/taskgroups.py, TaskGroup._abort() and _on_task_done()",
     "must": "if task.cancelled():"},
    {"key": "src_future_make_cancelled", "file": "src/Lib_asyncio_futures.py", "start": 132, "end": 144,
     "page": "CPython 3.12.16, Lib/asyncio/futures.py, _make_cancelled_error()",
     "must": "exc = exceptions.CancelledError(self._cancel_message)"},
    {"key": "src_future_cancel", "file": "src/Lib_asyncio_futures.py", "start": 146, "end": 159,
     "page": "CPython 3.12.16, Lib/asyncio/futures.py, Future.cancel()",
     "must": "if self._state != _PENDING:"},
    {"key": "src_future_result", "file": "src/Lib_asyncio_futures.py", "start": 189, "end": 203,
     "page": "CPython 3.12.16, Lib/asyncio/futures.py, Future.result()",
     "must": "raise self._make_cancelled_error()"},
    {"key": "src_exceptions", "file": "src/Lib_asyncio_exceptions.py", "start": 10, "end": 14,
     "page": "CPython 3.12.16, Lib/asyncio/exceptions.py",
     "must": "class CancelledError(BaseException):"},
    {"key": "src_cancel_all_tasks", "file": "src/Lib_asyncio_runners.py", "start": 198, "end": 206,
     "page": "CPython 3.12.16, Lib/asyncio/runners.py, _cancel_all_tasks()",
     "must": "loop.run_until_complete(tasks.gather(*to_cancel, return_exceptions=True))"},
    {"key": "src_cf_cancelled", "file": "src/Lib_concurrent_futures__base.py", "start": 49, "end": 51,
     "page": "CPython 3.12.16, Lib/concurrent/futures/_base.py, CancelledError",
     "must": "class CancelledError(Error):"},
]


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_docs() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in DOC_QUOTES:
        path = SOURCES / record["file"]
        haystack = norm(path.read_text(encoding="utf-8"))
        found = norm(record["must"]) in haystack
        quotes.append({**record, "verified": found, "sha256": sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def verify_sources() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in SOURCE_QUOTES:
        path = SOURCES / record["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        window = lines[record["start"] - 1:record["end"]]
        text = "\n".join(window)
        found = record["must"].lower() in text.lower() and bool(window)
        quotes.append({**record, "quote": text.strip("\n"), "lines": window,
                       "verified": found, "sha256": sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def main() -> None:
    docs, missing_docs = verify_docs()
    sources, missing_source = verify_sources()
    payload = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "total": len(docs) + len(sources),
        "verified": sum(1 for q in docs + sources if q["verified"]),
        "docs_total": len(docs), "source_total": len(sources),
        "missing": missing_docs + missing_source,
        "quotes": docs, "source_quotes": sources,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(docs)} ({len(missing_docs)} missing), sources {len(sources)} "
          f"({len(missing_source)} missing)")
    for key in missing_docs + missing_source:
        print("  MISSING", key)


if __name__ == "__main__":
    main()
