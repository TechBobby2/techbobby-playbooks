"""quickfix.py: one classified log line on RecursionError, everything else untouched."""
from __future__ import annotations

import logging

import pytest

import quickfix
import recurguard


def test_call_guarded_returns_value_when_no_error():
    assert quickfix.call_guarded(lambda x: x * 2, 21, fallback=-1) == 42


def test_call_guarded_catches_recursion_error_and_returns_fallback(caplog):
    def deep():
        raise RecursionError("maximum recursion depth exceeded while getting the repr "
                             "of an object")

    with caplog.at_level(logging.ERROR, logger="recurguard"):
        result = quickfix.call_guarded(deep, fallback={"error": "too-deep"})
    assert result == {"error": "too-deep"}
    assert len(caplog.records) == 1
    assert "[repr-call]" in caplog.records[0].getMessage()
    assert recurguard.ADVICE["repr-call"] in caplog.records[0].getMessage()


def test_call_guarded_lets_other_exceptions_through():
    def boom():
        raise KeyError("missing")

    with pytest.raises(KeyError):
        quickfix.call_guarded(boom, fallback=None)


def test_call_guarded_passes_args_and_kwargs():
    assert quickfix.call_guarded(lambda a, b=0: a + b, 3, b=4, fallback=0) == 7


def test_guard_decorator_keeps_name_and_handles_error(caplog):
    @quickfix.guard(fallback="fallback")
    def parse(depth):
        raise RecursionError("maximum recursion depth exceeded while decoding a JSON array "
                             "from a unicode string")

    with caplog.at_level(logging.ERROR, logger="recurguard"):
        assert parse(9998) == "fallback"
    assert parse.__name__ == "parse"
    assert "[json-decode-array]" in caplog.records[0].getMessage()


def test_guard_decorator_returns_normal_value():
    @quickfix.guard(fallback=None)
    def add(a, b):
        return a + b

    assert add(2, 3) == 5


def test_real_recursion_is_classified_as_python_frames(caplog):
    @quickfix.guard(fallback="stopped")
    def probe(n=0):
        return probe(n + 1)

    with caplog.at_level(logging.ERROR, logger="recurguard"):
        assert probe() == "stopped"
    assert "[python-frames]" in caplog.records[0].getMessage()
