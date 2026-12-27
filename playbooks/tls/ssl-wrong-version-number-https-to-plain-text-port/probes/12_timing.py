"""Time the module calls and six failing handshakes: 10 cells x 5 sessions x 9 rounds.

    python3 probes/12_timing.py    # writes results/12_timing.json (reference only)
"""
from __future__ import annotations

import socket
import sys
import time

from common import ROOT, save, summarise
from lab import Lab, client_context, describe, outcome_of

SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))
import wvn  # noqa: E402

NGINX_497 = (
    b"HTTP/1.1 400 Bad Request\r\nServer: nginx\r\nContent-Type: text/html\r\n"
    b"Connection: close\r\n\r\n<html><head><title>400 The plain HTTP request was sent to "
    b"HTTPS port</title></head></html>"
)
MESSAGE = "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)"
EXAMPLE = wvn.from_text(MESSAGE)
FIRST = b"HTTP/"


def handshake(payload: bytes, mode: str = "send") -> str:
    context = client_context()
    with Lab(payload, mode=mode) as lab:
        raw = socket.create_connection(("127.0.0.1", lab.port), timeout=2)
        raw.settimeout(0.5)
        try:
            tls = context.wrap_socket(raw, server_hostname="tls.test")
        except BaseException as exc:                            # noqa: BLE001
            try:
                raw.close()
            except OSError:
                pass
            return outcome_of(describe(exc))
        tls.close()
        return "ok"


def timed_handshake(payload: bytes, mode: str = "send"):
    """Set up the loopback server and the TCP connection, then time wrap_socket() alone."""
    def run() -> None:
        context = client_context()
        with Lab(payload, mode=mode) as lab:
            raw = socket.create_connection(("127.0.0.1", lab.port), timeout=2)
            raw.settimeout(0.5)
            started = time.perf_counter_ns()
            try:
                tls = context.wrap_socket(raw, server_hostname="tls.test")
            except BaseException as exc:                        # noqa: BLE001
                nonlocal outcome
                outcome = outcome_of(describe(exc))
                elapsed_box.append((time.perf_counter_ns() - started) / 1000.0)
                try:
                    raw.close()
                except OSError:
                    pass
                return
            elapsed_box.append((time.perf_counter_ns() - started) / 1000.0)
            tls.close()
    elapsed_box: list[float] = []
    outcome = "ok"
    run()
    return outcome, elapsed_box[0]


def handshake_cell(payload: bytes, mode: str = "send"):
    """One timed handshake per call, setup outside the clock."""
    state: dict = {}

    def fn() -> float:
        context = client_context()
        lab = Lab(payload, mode=mode)
        lab.__enter__()
        try:
            raw = socket.create_connection(("127.0.0.1", lab.port), timeout=2)
            raw.settimeout(0.5)
            started = time.perf_counter_ns()
            try:
                tls = context.wrap_socket(raw, server_hostname="tls.test")
            except BaseException as exc:                        # noqa: BLE001
                elapsed = (time.perf_counter_ns() - started) / 1000.0
                state.setdefault("outcome", outcome_of(describe(exc)))
                try:
                    raw.close()
                except OSError:
                    pass
                return elapsed
            elapsed = (time.perf_counter_ns() - started) / 1000.0
            tls.close()
            state.setdefault("outcome", "ok")
            return elapsed
        finally:
            lab.join()

    fn.state = state  # type: ignore[attr-defined]
    return fn


CELLS = [
    ("explain_us", "wvn.explain(SSLError, b'HTTP/')", lambda: wvn.explain(EXAMPLE, FIRST), "plain-text-port", None),
    ("record_header_us", "wvn.record_header(b'HTTP/')", lambda: wvn.record_header(FIRST), "0x5454", None),
    ("from_text_us", "wvn.from_text('[SSL: WRONG_VERSION_NUMBER] ...')", lambda: wvn.from_text(MESSAGE), "WRONG_VERSION_NUMBER", None),
    ("gate_us", "wvn.gate(SSLError, b'HTTP/')", lambda: wvn.gate(EXAMPLE, FIRST), "plain-text-port", None),
    ("http400_us", "wrap_socket: HTTP/1.1 400 page", None, "WRONG_VERSION_NUMBER", (NGINX_497, "send")),
    ("ssh_us", "wrap_socket: SSH-2.0 banner", None, "WRONG_VERSION_NUMBER", (b"SSH-2.0-OpenSSH_9.6p1\r\n", "send")),
    ("zero_us", "wrap_socket: five zero bytes", None, "WRONG_VERSION_NUMBER", (b"\x00\x00\x00\x00\x00", "send")),
    ("get_us", "wrap_socket: GET / HTTP/1.1", None, "HTTP_REQUEST", (b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", "send")),
    ("alert40_us", "wrap_socket: alert 40", None, "SSLV3_ALERT_HANDSHAKE_FAILURE", (b"\x15\x03\x03\x00\x02\x02\x28", "send")),
    ("eof_us", "wrap_socket: close after ClientHello", None, "UNEXPECTED_EOF_WHILE_READING", (b"", "close")),
]


def main() -> None:
    sessions = 5
    rounds = 9
    cells: dict[str, dict] = {}
    for key, label, fn, expected, handshake_args in CELLS:
        if handshake_args is not None:
            timed = handshake_cell(*handshake_args)
            timed()
            outcome = timed.state.get("outcome", expected)
            call = timed
        else:
            first = fn()
            outcome = first if isinstance(first, str) else expected
            call = fn
        session_medians: list[float] = []
        all_values: list[float] = []
        for _session in range(sessions):
            values = []
            for _round in range(rounds):
                started = time.perf_counter_ns()
                result = call()
                if handshake_args is not None:
                    values.append(float(result))
                else:
                    values.append((time.perf_counter_ns() - started) / 1000.0)
            all_values.extend(values)
            ordered = sorted(values)
            session_medians.append(ordered[len(ordered) // 2])
        stats = summarise(all_values, 2)
        median = stats["median"]
        cells[key] = {
            "label": label, "expected": expected, "outcome": outcome,
            "median_us": median, "min_us": stats["min"], "max_us": stats["max"],
            "session_low_us": round(min(session_medians), 2),
            "session_high_us": round(max(session_medians), 2),
            "calls_per_s": int(1_000_000 / median) if median > 0 else 0,
            "calls_per_round": 1, "sessions": sessions, "rounds_each": rounds,
        }
        print(f"{key:20s} {str(outcome):30s} median {median:9.2f} µs  "
              f"{stats['min']:.2f}-{stats['max']:.2f}")
    payload = {
        "meta": {"cells": len(CELLS), "sessions": sessions, "rounds_each": rounds,
                 "runs_total": len(CELLS) * sessions * rounds},
        "cells": cells,
    }
    save("12_timing.json", payload)


if __name__ == "__main__":
    main()
