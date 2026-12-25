"""Two helpers that stop a late submit from turning into a traceback."""
from __future__ import annotations

from executorshield import SubmitGate, safe_submit


def submit_or_none(executor, fn, *args, **kwargs):
    """Submit now if the pool is open; return None instead of raising once it has shut down."""
    return safe_submit(executor, fn, *args, **kwargs)["future"]


def guarded_executor(max_workers=None):
    """Return a SubmitGate around a new ThreadPoolExecutor."""
    return SubmitGate(max_workers=max_workers)
