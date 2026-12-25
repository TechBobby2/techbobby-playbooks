"""Name an executor shutdown error and keep late submits from becoming tracebacks.

"RuntimeError: cannot schedule new futures after interpreter shutdown" and its shorter
"after shutdown" sibling come from the same two flags in CPython's thread and process pools.
executorshield.classify() maps a message to the flag that closed the door. SubmitGate puts a
lock and an open/closed bit in front of a ThreadPoolExecutor or ProcessPoolExecutor so a late
submit returns None instead of raising while the pool is draining.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import sys
import threading
import time

PATTERNS = (
    ("brokenprocesspool", "a process in the process pool was terminated abruptly"),
    ("brokenprocesspool", "a child process terminated abruptly"),
    ("brokenthreadpool", "a thread initializer failed"),
    ("after-interpreter-shutdown", "cannot schedule new futures after interpreter shutdown"),
    ("after-shutdown", "cannot schedule new futures after shutdown"),
    ("asyncio-executor-shutdown", "executor shutdown has been called"),
    ("loop-closed", "event loop is closed"),
    ("shutdown-timeout", "did not finishing joining its threads"),
    ("atexit-registration-closed", "can't register atexit after shutdown"),
)

ADVICE = {
    "after-interpreter-shutdown": (
        "the interpreter is exiting and concurrent.futures.thread._shutdown is already True",
        "submit before the main thread returns; do not start worker-pool work from a daemon "
        "thread or an atexit hook",
    ),
    "after-shutdown": (
        "executor.shutdown() set this executor's _shutdown flag (or a worker saw the global "
        "flag during exit)",
        "close the submit side before calling shutdown(), or wrap the pool in SubmitGate",
    ),
    "asyncio-executor-shutdown": (
        "loop.shutdown_default_executor() has been called on this event loop",
        "finish run_in_executor() and asyncio.to_thread() work before that call; let "
        "asyncio.run() own shutdown",
    ),
    "loop-closed": (
        "run_in_executor() was called on a closed event loop",
        "submit from coroutines on the running loop, not from a saved loop or thread",
    ),
    "brokenthreadpool": (
        "a ThreadPoolExecutor initializer raised, so the pool is marked broken",
        "fix the initializer; every later submit raises BrokenThreadPool, not a shutdown error",
    ),
    "brokenprocesspool": (
        "a worker process terminated abruptly and the pool is broken",
        "inspect the child exit, rebuild the pool; shutdown flags are not the cause",
    ),
    "shutdown-timeout": (
        "shutdown_default_executor(timeout=...) returned while a worker thread still runs",
        "wait for blocking work before shutdown; the thread keeps running after the warning",
    ),
    "atexit-registration-closed": (
        "concurrent.futures.thread was imported for the first time after shutdown began",
        "import ThreadPoolExecutor at process start, never inside an atexit hook",
    ),
    "not-executor-error": (
        "the message is not an executor shutdown error",
        "log the full traceback; the cause is elsewhere",
    ),
}


def _text(exc: BaseException | str) -> str:
    return exc if isinstance(exc, str) else str(exc)


def classify(exc: BaseException | str) -> str:
    """Map an exception or a log line to the executor state it reports."""
    lower = _text(exc).lower()
    for name, needle in PATTERNS:
        if needle in lower:
            return name
    return "not-executor-error"


def explain(exc: BaseException | str) -> str:
    """One log line: class, kind, message, owner and the first change."""
    kind = classify(exc)
    head = type(exc).__name__ if isinstance(exc, BaseException) else "message"
    owner, first = ADVICE[kind]
    return f"{head} [{kind}] {_text(exc)} | owner={owner} | first={first}"


def executor_state(executor) -> dict:
    """Read the shutdown bit and live worker count without starting a thread."""
    cls = type(executor).__name__
    shutdown = bool(getattr(executor, "_shutdown",
                            getattr(executor, "_shutdown_thread", False)))
    threads = list(getattr(executor, "_threads", ()))
    alive = sum(1 for thread in threads if thread.is_alive())
    queued = 0
    work_queue = getattr(executor, "_work_queue", None)
    if work_queue is not None:
        try:
            queued = work_queue.qsize()
        except (AttributeError, NotImplementedError):
            queued = 0
    pending = getattr(executor, "_pending_work_items", None)
    if pending is not None:
        queued = len(pending)
    return {"class": cls, "shutdown": shutdown, "alive_threads": alive, "queued": queued}


SHUTDOWN_KINDS = ("after-shutdown", "after-interpreter-shutdown")


def safe_submit(executor, fn, *args, **kwargs) -> dict:
    """Submit once; return a result dict instead of raising after the executor closed."""
    try:
        future = executor.submit(fn, *args, **kwargs)
    except RuntimeError as exc:
        kind = classify(exc)
        if kind not in SHUTDOWN_KINDS:
            raise
        return {"submitted": False, "future": None, "reason": kind,
                "message": str(exc)}
    return {"submitted": True, "future": future, "reason": "", "message": ""}


class SubmitGate:
    """A close-aware front door: submit() returns None once the gate or pool is closed."""

    def __init__(self, executor=None, max_workers: int | None = None):
        self.executor = executor or cf.ThreadPoolExecutor(max_workers=max_workers)
        self._lock = threading.Lock()
        self._closed = False
        self._submitted = 0
        self._rejected = 0
        self._last_reason = ""

    def submit(self, fn, *args, **kwargs):
        with self._lock:
            if self._closed:
                self._rejected += 1
                return None
            try:
                future = self.executor.submit(fn, *args, **kwargs)
            except RuntimeError as exc:
                kind = classify(exc)
                if kind not in SHUTDOWN_KINDS:
                    raise
                self._closed = True
                self._rejected += 1
                self._last_reason = kind
                return None
            self._submitted += 1
            return future

    def close(self, wait: bool = True, cancel_futures: bool = False) -> None:
        # Mark the gate closed under the lock, then release it before shutdown():
        # shutdown(wait=True) joins running tasks, and a task that calls submit()
        # while it waits must get None at once instead of blocking on this lock.
        with self._lock:
            self._closed = True
        self.executor.shutdown(wait=wait, cancel_futures=cancel_futures)

    def stats(self) -> dict:
        with self._lock:
            report = {"submitted": self._submitted, "rejected": self._rejected,
                      "closed": self._closed, "last_reason": self._last_reason}
            report.update(executor_state(self.executor))
            return report

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close(wait=True)
        return False


def join_executor(executor, timeout: float | None = None) -> dict:
    """Close the submit side, join ThreadPoolExecutor workers up to timeout, and report survivors.

    ThreadPoolExecutor only: a process pool has no worker threads in _threads, so joining
    nothing would report timed_out=False while its work is still running.
    """
    if not isinstance(executor, cf.ThreadPoolExecutor):
        raise TypeError("join_executor() joins worker threads; pass a ThreadPoolExecutor, "
                        f"not {type(executor).__name__}")
    started = time.perf_counter()
    executor.shutdown(wait=False)
    threads = list(getattr(executor, "_threads", ()))
    deadline = None if timeout is None else time.monotonic() + timeout
    for thread in threads:
        remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
        thread.join(remaining)
    alive = sum(1 for thread in threads if thread.is_alive())
    return {"threads": len(threads), "alive": alive, "timed_out": alive > 0,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify an executor shutdown error.")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    parser.add_argument("--message", help="classify this message instead of probing a new pool")
    args = parser.parse_args(argv)
    if args.message:
        kind = classify(args.message)
        owner, first = ADVICE[kind]
        payload = {"kind": kind, "message": args.message, "owner": owner, "first": first}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"kind: {kind}")
            print(f"owner: {owner}")
            print(f"first: {first}")
        return 0
    pool = cf.ThreadPoolExecutor(max_workers=1)
    state = executor_state(pool)
    pool.shutdown(wait=True)
    sample = explain(RuntimeError("cannot schedule new futures after interpreter shutdown"))
    payload = {"executor": state, "sample": sample}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(f"executor state: class={state['class']} shutdown={state['shutdown']} "
              f"alive_threads={state['alive_threads']} queued={state['queued']}")
        print(f"sample: {sample}")
        print("gate: SubmitGate.submit() returns None after close instead of raising")
    return 0


if __name__ == "__main__":
    sys.exit(main())
