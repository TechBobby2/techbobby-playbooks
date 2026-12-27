"""Ten failing handshakes x 5 sessions x 5 runs: median, min to max and the session range.

    python3 probes/05_spread.py    # writes results/05_spread.json
"""
from __future__ import annotations

import socket
import time

from common import save, summarise
from lab import Lab, client_context, outcome_of, describe

NGINX_497 = (
    b"HTTP/1.1 400 Bad Request\r\nServer: nginx\r\nContent-Type: text/html\r\n"
    b"Connection: close\r\n\r\n<html><head><title>400 The plain HTTP request was sent to "
    b"HTTPS port</title></head></html>"
)

CELLS = [
    ("http400_wvn_us", "HTTP/1.1 400 page -> WRONG_VERSION_NUMBER", NGINX_497, "send"),
    ("ssh_wvn_us", "SSH-2.0 banner -> WRONG_VERSION_NUMBER", b"SSH-2.0-OpenSSH_9.6p1\r\n", "send"),
    ("smtp_wvn_us", "220 SMTP banner -> WRONG_VERSION_NUMBER",
     b"220 mail.example.com ESMTP Postfix\r\n", "send"),
    ("zero_wvn_us", "five zero bytes -> WRONG_VERSION_NUMBER", b"\x00\x00\x00\x00\x00", "send"),
    ("ssl2ver_wvn_us", "record version 0200 -> WRONG_VERSION_NUMBER",
     b"\x16\x02\x00\x00\x05hello", "send"),
    ("get_http_request_us", "GET / HTTP/1.1 -> HTTP_REQUEST",
     b"GET / HTTP/1.1\r\nHost: example.com\r\n\r\n", "send"),
    ("alert40_us", "alert 40 (handshake_failure) -> SSLV3_ALERT_HANDSHAKE_FAILURE",
     b"\x15\x03\x03\x00\x02\x02\x28", "send"),
    ("alert70_us", "alert 70 (protocol_version) -> TLSV1_ALERT_PROTOCOL_VERSION",
     b"\x15\x03\x03\x00\x02\x02\x46", "send"),
    ("eof_close_us", "close after ClientHello -> UNEXPECTED_EOF_WHILE_READING", b"", "close"),
    ("hs_garbage_us", "handshake record 0303 garbage -> UNEXPECTED_MESSAGE",
     b"\x16\x03\x03\x00\x05hello", "send"),
]


def one(payload: bytes, mode: str) -> tuple[float, str]:
    context = client_context()
    with Lab(payload, mode=mode) as lab:
        raw = socket.create_connection(("127.0.0.1", lab.port), timeout=2)
        raw.settimeout(0.5)
        started = time.perf_counter_ns()
        try:
            tls = context.wrap_socket(raw, server_hostname="tls.test")
        except BaseException as exc:                            # noqa: BLE001 - recorded
            elapsed = (time.perf_counter_ns() - started) / 1000.0
            try:
                raw.close()
            except OSError:
                pass
            return elapsed, outcome_of(describe(exc))
        tls.close()
        return (time.perf_counter_ns() - started) / 1000.0, "ok"


def main() -> None:
    sessions = 5
    runs_each = 5
    cells: dict[str, dict] = {}
    for key, label, payload, mode in CELLS:
        outcome = one(payload, mode)[1]
        all_values: list[float] = []
        session_medians: list[float] = []
        for _session in range(sessions):
            values = []
            for _run in range(runs_each):
                values.append(one(payload, mode)[0])
            all_values.extend(values)
            ordered = sorted(values)
            session_medians.append(ordered[len(ordered) // 2])
        stats = summarise(all_values, 2)
        cells[key] = {
            "label": label, "outcome": outcome,
            "median": stats["median"], "min": stats["min"], "max": stats["max"],
            "session_low": round(min(session_medians), 2),
            "session_high": round(max(session_medians), 2),
            "runs": runs_each * sessions, "sessions": sessions, "unit": "µs",
        }
        print(f"{key:24s} {outcome:32s} median {stats['median']:8.2f} µs  "
              f"{stats['min']:.2f}-{stats['max']:.2f}  session "
              f"{min(session_medians):.2f}-{max(session_medians):.2f}")
    payload = {
        "meta": {"cells": len(CELLS), "sessions": sessions, "runs_each": runs_each,
                 "runs_total": len(CELLS) * sessions * runs_each},
        "cells": cells,
    }
    save("05_spread.json", payload)


if __name__ == "__main__":
    main()
