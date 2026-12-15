"""The three timeouts a client can hit, and whether each one counts from the last byte or from
the first.

The header and body timers are per read, so a request that takes longer in total than the
configured value still completes as long as it never pauses for that long. Six runs per case.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

import socket
import time

from closer import Edge
from measure import span, write
from origin import Origin

RUNS = 6
HEADER_TIMEOUT = 1.0
BODY_TIMEOUT = 1.0
KEEPALIVE_TIMEOUT = 1.5
SEND_TIMEOUT = 1.0
PROXY_TIMEOUT = 1.0
SMALL_HEAD = b"GET / HTTP/1.0\r\n\r\n"
BODY = b"0123456789ab"
BIG = 4_000_000


def trickle(sock: socket.socket, payload: bytes, gap: float) -> tuple[float, int]:
    """One byte at a time. Returns how long the script kept sending and how many bytes landed."""
    started = time.monotonic()
    sent = 0
    for index in range(len(payload)):
        try:
            sock.sendall(payload[index:index + 1])
        except OSError:
            break
        sent += 1
        if index + 1 < len(payload):
            time.sleep(gap)
    return time.monotonic() - started, sent


def read_all(sock: socket.socket, timeout: float = 6.0) -> dict:
    sock.settimeout(timeout)
    raw = b""
    outcome = "eof"
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            raw += chunk
    except socket.timeout:
        outcome = "timeout"
    except ConnectionResetError:
        outcome = "reset"
    first = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    parts = first.split(" ")
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
    return {"bytes": len(raw), "status": status, "outcome": outcome}


def case(name: str) -> dict:
    delay = 3.0 if name == "proxy_timeout" else 0.0
    body_bytes = BIG if name == "send_timeout" else 2000
    origin = Origin(delay=delay, body_bytes=body_bytes).start()
    edge = Edge(upstream=origin.address, client_header_timeout=HEADER_TIMEOUT,
                client_body_timeout=BODY_TIMEOUT, keepalive_timeout=KEEPALIVE_TIMEOUT,
                send_timeout=SEND_TIMEOUT, proxy_read_timeout=PROXY_TIMEOUT).start()
    sock = socket.create_connection(("127.0.0.1", edge.port), timeout=8)
    view: dict = {}
    sent_total_s = None
    sent_bytes = None
    try:
        if name == "head_trickle_under":
            sent_total_s, sent_bytes = trickle(sock, SMALL_HEAD, 0.12)
            view = read_all(sock)
        elif name == "head_trickle_over":
            sent_total_s, sent_bytes = trickle(sock, SMALL_HEAD, 1.3)
            view = read_all(sock)
        elif name == "body_trickle_under":
            sock.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 12\r\n\r\n")
            sent_total_s, sent_bytes = trickle(sock, BODY, 0.3)
            view = read_all(sock)
        elif name == "body_trickle_over":
            sock.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 12\r\n\r\n")
            sent_total_s, sent_bytes = trickle(sock, BODY, 1.4)
            view = read_all(sock)
        elif name == "keepalive_expiry":
            sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
            raw = b""
            sock.settimeout(5.0)
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                raw += chunk
                if len(raw) > 2_500:
                    break
            view = {"bytes": len(raw), "status": 200, "outcome": "eof"}
        elif name == "send_timeout":
            sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
            time.sleep(SEND_TIMEOUT * 2.5)
            view = read_all(sock, timeout=3.0)
        elif name == "proxy_timeout":
            sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
            view = read_all(sock, timeout=4.0)
        else:
            raise SystemExit(f"unknown case {name}")
    finally:
        time.sleep(0.3)
        access = list(edge.access)
        traces = list(edge.trace)
        errors = [row["message"] for row in edge.error_log]
        edge.stop()
        origin.stop()
        try:
            sock.close()
        except OSError:
            pass

    trace = traces[0] if traces else {"phases": []}
    closer_ms = None
    if name == "keepalive_expiry":
        # The server closed it; the time it took is the last phase entry's offset.
        last = [row for row in trace.get("phases", []) if row["event"] in ("timeout", "eof")]
        closer_ms = last[-1]["at_ms"] if last else None
    fired_after_last_byte = None
    if name in ("head_trickle_over", "body_trickle_over") and access:
        last_read = [row["at_ms"] for row in trace.get("phases", []) if row["event"] == "read"]
        if last_read:
            fired_after_last_byte = round(access[-1]["at_ms"] - last_read[-1], 1)
    send_after_start = None
    if name == "send_timeout" and access and trace.get("started_sending_at_ms") is not None:
        send_after_start = round(access[-1]["at_ms"] - trace["started_sending_at_ms"], 1)
    proxy_after_request = None
    if name == "proxy_timeout" and access and trace.get("phases"):
        first = min(row["at_ms"] for row in trace["phases"] if row["event"] == "read")
        proxy_after_request = round(access[-1]["at_ms"] - first, 1)
    return {"statuses": [row["status"] for row in access], "client": view,
            "errors": errors, "sent_total_s": None if sent_total_s is None
            else round(sent_total_s, 2),
            "fired_after_last_byte_ms": fired_after_last_byte,
            "keepalive_close_ms": closer_ms,
            "send_timeout_ms": send_after_start,
            "request_to_504_ms": proxy_after_request,
            "bytes_written_before_timeout": access[-1]["bytes_sent"]
            if name == "send_timeout" and access else None,
            "bytes_before_408": view.get("bytes") if name == "send_timeout" else None}


CASES = ["head_trickle_under", "head_trickle_over", "body_trickle_under", "body_trickle_over",
         "keepalive_expiry", "send_timeout", "proxy_timeout"]


def main() -> None:
    record = {"settings": {"client_header_timeout_s": HEADER_TIMEOUT,
                           "client_body_timeout_s": BODY_TIMEOUT,
                           "keepalive_timeout_s": KEEPALIVE_TIMEOUT,
                           "send_timeout_s": SEND_TIMEOUT,
                           "proxy_read_timeout_s": PROXY_TIMEOUT,
                           "runs_each": RUNS},
              "cases": {}}
    for name in CASES:
        runs = [case(name) for _ in range(RUNS)]
        statuses = sorted({str(status) for run in runs for status in run["statuses"]})
        summary = {
            "statuses": statuses,
            "client_status": sorted({str(run["client"].get("status")) for run in runs}),
            "client_bytes": span([run["client"].get("bytes", 0) for run in runs])["median"],
            "sent_total_s": span([run["sent_total_s"] for run in runs
                                  if run["sent_total_s"] is not None])
            if any(run["sent_total_s"] is not None for run in runs) else None,
            "fired_after_last_byte_ms": span([run["fired_after_last_byte_ms"] for run in runs
                                              if run["fired_after_last_byte_ms"] is not None])
            if any(run["fired_after_last_byte_ms"] is not None for run in runs) else None,
            "keepalive_close_ms": span([run["keepalive_close_ms"] for run in runs
                                        if run["keepalive_close_ms"] is not None])
            if any(run["keepalive_close_ms"] is not None for run in runs) else None,
            "send_timeout_ms": span([run["send_timeout_ms"] for run in runs
                                     if run["send_timeout_ms"] is not None])
            if any(run["send_timeout_ms"] is not None for run in runs) else None,
            "bytes_written_before_timeout": span([run["bytes_written_before_timeout"]
                                                  for run in runs
                                                  if run["bytes_written_before_timeout"]
                                                  is not None], 0)
            if any(run["bytes_written_before_timeout"] is not None for run in runs) else None,
            "request_to_504_ms": span([run["request_to_504_ms"] for run in runs
                                       if run["request_to_504_ms"] is not None])
            if any(run["request_to_504_ms"] is not None for run in runs) else None,
            "errors": sorted({message for run in runs for message in run["errors"]}),
        }
        record["cases"][name] = {"summary": summary, "runs": runs}
        print(f"{name:<20} status={statuses} client={summary['client_status']} "
              f"total_s={summary['sent_total_s']} fired={summary['fired_after_last_byte_ms']} "
              f"keepalive={summary['keepalive_close_ms']} "
              f"send_timeout={summary['send_timeout_ms']} "
              f"sent_before={summary['bytes_written_before_timeout']} "
              f"504={summary['request_to_504_ms']}")
    write("04_timeouts", record)


if __name__ == "__main__":
    main()
