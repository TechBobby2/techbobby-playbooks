"""Verify every quotation against the saved documentation pages and CPython source lines.

    python3 probes/09_sources.py    # reads sources/ -> results/09_sources.json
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
OUT = ROOT / "results" / "09_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


DOC_QUOTES = [
    {"key": "doc_map_after_shutdown", "file": "pycf.txt",
     "page": "Python 3.12 concurrent.futures — Executor.shutdown()",
     "must": "Calls to Executor.submit() and Executor.map() made after shutdown will raise RuntimeError."},
    {"key": "doc_pending_futures_exit", "file": "pycf.txt",
     "page": "Python 3.12 concurrent.futures — Executor.shutdown()",
     "must": "Regardless of the value of wait, the entire Python program will not exit until all pending futures are done executing."},
    {"key": "doc_cancel_futures", "file": "pycf.txt",
     "page": "Python 3.12 concurrent.futures — Executor.shutdown()",
     "must": "If cancel_futures is True, this method will cancel all pending futures that the executor has not started running."},
    {"key": "doc_threads_joined", "file": "pycf.txt",
     "page": "Python 3.12 concurrent.futures — ThreadPoolExecutor",
     "must": "All threads enqueued to ThreadPoolExecutor will be joined before the interpreter can exit."},
    {"key": "doc_exit_handler_before_atexit", "file": "pycf.txt",
     "page": "Python 3.12 concurrent.futures — ThreadPoolExecutor",
     "must": "Note that the exit handler which does this is executed before any exit handlers added using atexit."},
    {"key": "doc_shutdown_default_schedule", "file": "pyasyncio_loop.txt",
     "page": "Python 3.12 asyncio — loop.shutdown_default_executor()",
     "must": "Schedule the closure of the default executor and wait for it to join all of the threads in the ThreadPoolExecutor."},
    {"key": "doc_shutdown_default_raises", "file": "pyasyncio_loop.txt",
     "page": "Python 3.12 asyncio — loop.shutdown_default_executor()",
     "must": "Once this method has been called, using the default executor with loop.run_in_executor() will raise a RuntimeError."},
    {"key": "doc_shutdown_default_timeout", "file": "pyasyncio_loop.txt",
     "page": "Python 3.12 asyncio — loop.shutdown_default_executor()",
     "must": "If the timeout is reached, a RuntimeWarning is emitted and the default executor is terminated without waiting for its threads to finish joining."},
    {"key": "doc_shutdown_default_note", "file": "pyasyncio_loop.txt",
     "page": "Python 3.12 asyncio — loop.shutdown_default_executor()",
     "must": "Do not call this method when using asyncio.run(), as the latter handles default executor shutdown automatically."},
    {"key": "doc_to_thread", "file": "pyasyncio_task.txt",
     "page": "Python 3.12 asyncio — Coroutines and Tasks (to_thread)",
     "must": "by using asyncio.to_thread(), we can run it in a separate thread without blocking the event loop."},
    {"key": "doc_daemon_threads", "file": "pythreading.txt",
     "page": "Python 3.12 threading — Daemon Threads",
     "must": "Daemon threads are abruptly stopped at shutdown. Their resources (such as open files, database transactions, etc.) may not be released properly."},
    {"key": "doc_atexit_order", "file": "pyatexit.txt",
     "page": "Python 3.12 atexit — atexit.register()",
     "must": "all functions registered are called in last in, first out order."},
    {"key": "doc_atexit_exception", "file": "pyatexit.txt",
     "page": "Python 3.12 atexit — atexit.register()",
     "must": "If an exception is raised during execution of the exit handlers, a traceback is printed (unless SystemExit is raised) and the exception information is saved."},
    {"key": "doc_is_finalizing", "file": "pysys.txt",
     "page": "Python 3.12 sys — sys.is_finalizing()",
     "must": "Return True if the Python interpreter is shutting down, False otherwise."},
    {"key": "doc_runner_timeout", "file": "pyasyncio_runner.txt",
     "page": "Python 3.12 asyncio — asyncio.run()",
     "must": "The executor is given a timeout duration of 5 minutes to shutdown."},
]

SOURCE_QUOTES = [
    {"key": "src_thread_global_flag", "file": "src/concurrent_futures_thread.py", "start": 18, "end": 21,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, global _shutdown",
     "must": "_shutdown = False"},
    {"key": "src_thread_python_exit", "file": "src/concurrent_futures_thread.py", "start": 23, "end": 31,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, _python_exit()",
     "must": "_shutdown = True"},
    {"key": "src_thread_register_atexit", "file": "src/concurrent_futures_thread.py", "start": 33, "end": 37,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, registration",
     "must": "threading._register_atexit(_python_exit)"},
    {"key": "src_thread_worker_flag", "file": "src/concurrent_futures_thread.py", "start": 98, "end": 110,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, _worker() exit path",
     "must": "if _shutdown or executor is None or executor._shutdown:"},
    {"key": "src_thread_submit_checks", "file": "src/concurrent_futures_thread.py", "start": 165, "end": 174,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, submit() checks",
     "must": "raise RuntimeError('cannot schedule new futures after shutdown')"},
    {"key": "src_thread_shutdown_method", "file": "src/concurrent_futures_thread.py", "start": 220, "end": 236,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, shutdown()",
     "must": "self._shutdown = True"},
    {"key": "src_thread_shutdown_join", "file": "src/concurrent_futures_thread.py", "start": 237, "end": 239,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, shutdown(wait=True)",
     "must": "t.join()"},
    {"key": "src_thread_initializer_fail", "file": "src/concurrent_futures_thread.py", "start": 70, "end": 79,
     "page": "CPython 3.12.16, Lib/concurrent/futures/thread.py, _worker() initializer",
     "must": "executor._initializer_failed()"},
    {"key": "src_process_python_exit", "file": "src/concurrent_futures_process.py", "start": 98, "end": 106,
     "page": "CPython 3.12.16, Lib/concurrent/futures/process.py, _python_exit()",
     "must": "_global_shutdown = True"},
    {"key": "src_process_submit_checks", "file": "src/concurrent_futures_process.py", "start": 802, "end": 810,
     "page": "CPython 3.12.16, Lib/concurrent/futures/process.py, submit() checks",
     "must": "cannot schedule new futures after '"},
    {"key": "src_process_add_call_item", "file": "src/concurrent_futures_process.py", "start": 391, "end": 412,
     "page": "CPython 3.12.16, Lib/concurrent/futures/process.py, add_call_item_to_queue()",
     "must": "if work_item.future.set_running_or_notify_cancel():"},
    {"key": "src_process_cancel_pending", "file": "src/concurrent_futures_process.py", "start": 528, "end": 543,
     "page": "CPython 3.12.16, Lib/concurrent/futures/process.py, flag_executor_shutting_down()",
     "must": "if not work_item.future.cancel():"},
    {"key": "src_base_map_submits", "file": "src/concurrent_futures_base.py", "start": 605, "end": 611,
     "page": "CPython 3.12.16, Lib/concurrent/futures/_base.py, Executor.map()",
     "must": "fs = [self.submit(fn, *args) for args in zip(*iterables)]"},
    {"key": "src_asyncio_default_executor_check", "file": "src/asyncio_base_events.py", "start": 543, "end": 549,
     "page": "CPython 3.12.16, Lib/asyncio/base_events.py, _check_closed() and _check_default_executor()",
     "must": "raise RuntimeError('Executor shutdown has been called')"},
    {"key": "src_asyncio_shutdown_default_executor", "file": "src/asyncio_base_events.py", "start": 590, "end": 610,
     "page": "CPython 3.12.16, Lib/asyncio/base_events.py, shutdown_default_executor()",
     "must": "self._executor_shutdown_called = True"},
    {"key": "src_asyncio_shutdown_timeout_warning", "file": "src/asyncio_base_events.py", "start": 604, "end": 610,
     "page": "CPython 3.12.16, Lib/asyncio/base_events.py, shutdown_default_executor() timeout",
     "must": "The executor did not finishing joining"},
    {"key": "src_asyncio_run_in_executor", "file": "src/asyncio_base_events.py", "start": 853, "end": 867,
     "page": "CPython 3.12.16, Lib/asyncio/base_events.py, run_in_executor()",
     "must": "self._check_default_executor()"},
    {"key": "src_asyncio_runner_close", "file": "src/asyncio_runners.py", "start": 64, "end": 79,
     "page": "CPython 3.12.16, Lib/asyncio/runners.py, Runner.close()",
     "must": "loop.shutdown_default_executor(constants.THREAD_JOIN_TIMEOUT)"},
    {"key": "src_asyncio_to_thread", "file": "src/asyncio_threads.py", "start": 22, "end": 25,
     "page": "CPython 3.12.16, Lib/asyncio/threads.py, to_thread()",
     "must": "return await loop.run_in_executor(None, func_call)"},
    {"key": "src_threading_register_atexit", "file": "src/threading.py", "start": 1550, "end": 1556,
     "page": "CPython 3.12.16, Lib/threading.py, _register_atexit()",
     "must": "just before all"},
    {"key": "src_threading_shutdown_calls", "file": "src/threading.py", "start": 1588, "end": 1594,
     "page": "CPython 3.12.16, Lib/threading.py, _shutdown() hook order",
     "must": "for atexit_call in reversed(_threading_atexits):"},
    {"key": "src_threading_joins_nondaemon", "file": "src/threading.py", "start": 1613, "end": 1625,
     "page": "CPython 3.12.16, Lib/threading.py, _shutdown() joins non-daemon threads",
     "must": "# Join all non-deamon threads"},
    {"key": "src_atexit_reverse_loop", "file": "src/atexitmodule.c", "start": 129, "end": 140,
     "page": "CPython 3.12.16, Modules/atexitmodule.c, atexit_callfuncs()",
     "must": "for (int i = state->ncallbacks - 1; i >= 0; i--)"},
    {"key": "src_pylifecycle_finalizing_before_threads", "file": "src/pylifecycle.c", "start": 1826, "end": 1830,
     "page": "CPython 3.12.16, Python/pylifecycle.c, Py_FinalizeEx() ordering",
     "must": "wait_for_thread_shutdown(tstate);"},
    {"key": "src_pylifecycle_finalizing_flag_after", "file": "src/pylifecycle.c", "start": 1860, "end": 1864,
     "page": "CPython 3.12.16, Python/pylifecycle.c, finalizing flag set after thread shutdown",
     "must": "_PyRuntimeState_SetFinalizing(runtime, tstate);"},
    {"key": "src_sys_is_finalizing", "file": "src/sysmodule.c", "start": 2189, "end": 2194,
     "page": "CPython 3.12.16, Python/sysmodule.c, sys_is_finalizing_impl()",
     "must": "return PyBool_FromLong(_Py_IsFinalizing());"},
]


def verify_docs() -> tuple[list[dict], list[str]]:
    records, missing = [], []
    for spec in DOC_QUOTES:
        path = SOURCES / spec["file"]
        text = norm(path.read_text(encoding="utf-8"))
        quote = norm(spec["must"])
        ok = quote in text
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": None, "line_end": None, "quote": quote,
            "must": spec["must"], "lines": [quote],
            "sha256": hashlib.sha256(quote.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def verify_sources() -> tuple[list[dict], list[str]]:
    records, missing = [], []
    for spec in SOURCE_QUOTES:
        path = SOURCES / spec["file"]
        lines = path.read_text(encoding="utf-8").split("\n")
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and norm(spec["must"]) in quote
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "must": spec["must"], "lines": [line.rstrip("\n") for line in slice_lines],
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def main() -> None:
    downloads_path = SOURCES / "downloads.json"
    downloads = json.loads(downloads_path.read_text(encoding="utf-8")) if downloads_path.exists() else {}
    quotes, missing = verify_docs()
    source_quotes, missing_source = verify_sources()
    missing += missing_source
    verified = sum(1 for record in quotes + source_quotes if record["verified"])
    total = len(quotes) + len(source_quotes)
    payload = {"verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": total,
               "verified": verified, "missing": missing,
               "docs_total": len(quotes), "source_total": len(source_quotes),
               "quotes": quotes, "source_quotes": source_quotes, "downloads": downloads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"quotes verified: {verified}/{total} (docs {len(quotes)}, source {len(source_quotes)});"
          f" missing: {missing}")
    for record in quotes + source_quotes:
        print(f"  {record['key']:38} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file'].split('/')[-1]}:{record['line_start']} {record['quote'][:70]}")


if __name__ == "__main__":
    main()
