"""Catch a RecursionError, log one classified line, and return a fallback.

    from quickfix import guard, call_guarded

    @guard(fallback={"error": "too-deep"})
    def parse(nested): ...
"""
from __future__ import annotations

import functools
import logging

import recurguard

log = logging.getLogger("recurguard")


def call_guarded(fn, *args, fallback=None, **kwargs):
    """Call fn; on RecursionError log recurguard.explain() and return fallback."""
    try:
        return fn(*args, **kwargs)
    except RecursionError as exc:
        log.error("%s", recurguard.explain(exc))
        return fallback


def guard(fallback=None):
    """Decorator form of call_guarded()."""
    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            return call_guarded(fn, *args, fallback=fallback, **kwargs)
        return inner
    return wrap
