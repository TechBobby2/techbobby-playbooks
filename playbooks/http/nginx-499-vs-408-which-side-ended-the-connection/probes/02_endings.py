"""One run per way a connection can end, with the access line, the error line and the client's
own view recorded side by side.

Fourteen scenarios, five runs each. The server is the reproduction in sandbox/closer.py; the
client is a raw socket, so the bytes and the timing are the kernel's, not a library's.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

import socket
import struct
import time

from closer import Edge
from measure import span, write
from origin import Origin

RUNS = 5
HEADER_TIMEOUT = 1.0
BODY_TIMEOUT = 1.0
KEEPALIVE_TIMEOUT = 2.0
SEND_TIMEOUT = 1.0
PROXY_TIMEOUT = 3.0
SLOW_UPSTREAM = 2.0
BIG_BODY = 4_000_000

GET = b"GET / HTTP/1.1\r\nHost: edge.test\r\n\r\n"
PARTIAL_HEAD = b"GET / HTTP/1.1\r\nHost: edge.test\r\nX-Half: "
PARTIAL_LINE = b"GET / HT"
POST_HEAD = b"POST / HTTP/1.1\r\nHost: edge.test\r\nContent-Length: 10\r\n\r\n"


def linger_reset(sock: socket.socket) -> None:
    """Close with a reset rather than a FIN: the peer reads ECONNRESET, not end of file."""
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    sock.close()


def read_until_close(sock: socket.socket, timeout: float = 4.0) -> dict:
    chunks = []
    sock.settimeout(timeout)
    outcome = "eof"
    try:
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    except socket.timeout:
        outcome = "timeout"
    except ConnectionResetError:
        outcome = "reset"
    body = b"".join(chunks)
    first = body.split(b"\r\n", 1)[0].decode("latin-1", "replace") if body else ""
    status = None
    parts = first.split(" ")
    if len(parts) > 1 and parts[1].isdigit():
        status = int(parts[1])
    return {"bytes": len(body), "status": status, "outcome": outcome,
            "empty": not body}


def client_view(sock: socket.socket, timeout: float = 4.0) -> dict:
    return read_until_close(sock, timeout)


def read_response(sock: socket.socket, timeout: float = 4.0) -> dict:
    """Read headers and the announced body, then stop: the connection stays open."""
    sock.settimeout(timeout)
    raw = b""
    try:
        while b"\r\n\r\n" not in raw:
            chunk = sock.recv(65536)
            if not chunk:
                break
            raw += chunk
        head, _, body = raw.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n")[1:]:
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-length":
                length = int(value.strip())
        while len(body) < length:
            chunk = sock.recv(65536)
            if not chunk:
                break
            body += chunk
    except (socket.timeout, ConnectionResetError):
        pass
    first = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    parts = first.split(" ")
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
    return {"bytes": len(body), "status": status, "outcome": "read", "empty": not body}


def _edge(origin: Origin, **overrides) -> Edge:
    settings = dict(upstream=origin.address, client_header_timeout=HEADER_TIMEOUT,
                    client_body_timeout=BODY_TIMEOUT, keepalive_timeout=KEEPALIVE_TIMEOUT,
                    send_timeout=SEND_TIMEOUT, proxy_read_timeout=PROXY_TIMEOUT)
    settings.update(overrides)
    return Edge(**settings)


def scenario(name: str) -> dict:
    delay = SLOW_UPSTREAM if name.startswith(("upstream", "half_close_slow")) else 0.0
    if name == "origin_timeout":
        delay = PROXY_TIMEOUT + 1.0
    body_bytes = BIG_BODY if name in ("slow_reader", "send_abort") else 2000
    origin = Origin(delay=delay, body_bytes=body_bytes).start()
    cacheable = name == "upstream_abort_cacheable"
    edge = _edge(origin, cacheable=cacheable).start()
    sock = socket.create_connection(("127.0.0.1", edge.port), timeout=5)
    view: dict = {}
    action_at = None
    last_byte_at = None
    try:
        if name == "connect_close":
            action_at = time.monotonic()
            sock.close()
        elif name == "connect_reset":
            action_at = time.monotonic()
            linger_reset(sock)
        elif name == "idle_timeout":
            time.sleep(HEADER_TIMEOUT * 1.6)
            view = client_view(sock, timeout=2.0)
        elif name == "partial_head_close":
            sock.sendall(PARTIAL_HEAD)
            last_byte_at = time.monotonic()
            time.sleep(0.05)
            action_at = time.monotonic()
            sock.close()
        elif name == "partial_head_reset":
            sock.sendall(PARTIAL_HEAD)
            last_byte_at = time.monotonic()
            time.sleep(0.05)
            action_at = time.monotonic()
            linger_reset(sock)
        elif name == "slow_head_408":
            sock.sendall(PARTIAL_LINE)
            last_byte_at = time.monotonic()
            view = client_view(sock, timeout=HEADER_TIMEOUT * 3)
        elif name == "body_stall_408":
            sock.sendall(POST_HEAD + b"012")
            last_byte_at = time.monotonic()
            view = client_view(sock, timeout=BODY_TIMEOUT * 3)
        elif name == "body_reset":
            sock.sendall(POST_HEAD + b"012")
            time.sleep(0.05)
            action_at = time.monotonic()
            linger_reset(sock)
        elif name == "send_abort":
            sock.sendall(GET)
            # Long enough that the head and some of the body are certainly on the socket, so
            # the run measures a close mid-response rather than a race with the first write.
            time.sleep(0.15)
            action_at = time.monotonic()
            sock.close()
        elif name == "body_close":
            sock.sendall(POST_HEAD + b"012")
            last_byte_at = time.monotonic()
            time.sleep(0.05)
            action_at = time.monotonic()
            sock.close()
        elif name in ("upstream_abort", "upstream_abort_cacheable"):
            sock.sendall(GET)
            time.sleep(0.2)
            action_at = time.monotonic()
            sock.close()
        elif name == "upstream_reset":
            sock.sendall(GET)
            time.sleep(0.2)
            action_at = time.monotonic()
            linger_reset(sock)
        elif name == "half_close_slow":
            sock.sendall(GET)
            time.sleep(0.1)
            action_at = time.monotonic()
            sock.shutdown(socket.SHUT_WR)
        elif name == "half_close_fast":
            sock.sendall(GET)
            action_at = time.monotonic()
            sock.shutdown(socket.SHUT_WR)
            view = client_view(sock, timeout=2.0)
        elif name == "slow_reader":
            sock.sendall(GET)
            time.sleep(SEND_TIMEOUT * 2.5)
            view = client_view(sock, timeout=3.0)
        elif name == "response_complete":
            sock.sendall(GET)
            view = read_response(sock, timeout=3.0)
            action_at = time.monotonic()
            sock.close()
        elif name == "keepalive_idle":
            sock.sendall(GET)
            view = read_response(sock, timeout=3.0)
            sock.settimeout(KEEPALIVE_TIMEOUT * 1.6)
            try:
                extra = sock.recv(65536)
                view["after_keepalive"] = "eof" if not extra else f"{len(extra)} bytes"
            except socket.timeout:
                view["after_keepalive"] = "still open"
            sock.close()
        elif name == "origin_timeout":
            sock.sendall(GET)
            view = client_view(sock, timeout=PROXY_TIMEOUT * 2)
        else:
            raise SystemExit(f"unknown scenario {name}")
    finally:
        # A cacheable upstream keeps working after the client goes, so the line it writes
        # arrives when the origin finishes rather than when the client left.
        time.sleep(delay + 0.5 if cacheable else 0.35)
        access = list(edge.access)
        errors = list(edge.error_log)
        traces = list(edge.trace)
        stored = list(edge.stored)
        edge.stop()
        counts = origin.counts()
        origin.stop()
        try:
            sock.close()
        except OSError:
            pass

    trace = traces[0] if traces else {"phases": [], "started": time.monotonic()}
    notice_ms = None
    if trace.get("client_event_at_ms") is not None and action_at is not None:
        noticed = trace["started"] + trace["client_event_at_ms"] / 1000
        notice_ms = round((noticed - action_at) * 1000, 1)
    status_ms = None
    if last_byte_at is not None and access:
        status_ms = round((trace["started"] + access[-1]["at_ms"] / 1000 - last_byte_at) * 1000, 1)
    return {
        "client": view,
        "statuses": [row["status"] for row in access],
        "access": access,
        "errors": [{"message": row["message"], "phase": row["phase"], "event": row["event"]}
                   for row in errors],
        "phases": trace.get("phases", []),
        "notice_ms": notice_ms,
        "status_after_last_byte_ms": status_ms,
        "origin": counts,
        "stored": stored,
        "upstream_kept": bool(trace.get("upstream_kept")),
        "sent_before_timeout": trace.get("sent_before_timeout"),
    }


SCENARIOS = [
    "connect_close", "connect_reset", "idle_timeout", "partial_head_close",
    "partial_head_reset", "slow_head_408", "body_stall_408", "body_close", "body_reset",
    "send_abort",
    "upstream_abort", "upstream_abort_cacheable", "upstream_reset", "slow_reader",
    "response_complete", "keepalive_idle", "origin_timeout",
]


def summarise(runs: list[dict]) -> dict:
    first = runs[0]
    statuses = sorted({str(status) for run in runs for status in run["statuses"]})
    notice = [run["notice_ms"] for run in runs if run["notice_ms"] is not None]
    after = [run["status_after_last_byte_ms"] for run in runs
             if run["status_after_last_byte_ms"] is not None]
    return {
        "runs": len(runs),
        "statuses": statuses,
        "lines_per_run": sorted({len(run["statuses"]) for run in runs}),
        "errors": sorted({row["message"] for run in runs for row in run["errors"]
                          if row["message"]}),
        "error_phases": sorted({row["phase"] for run in runs for row in run["errors"]}),
        "client_status": sorted({str(run["client"].get("status")) for run in runs
                                 if run["client"]}),
        "client_bytes": span([run["client"].get("bytes", 0) for run in runs if run["client"]])["median"]
        if any(run["client"] for run in runs) else None,
        "client_empty": all(run["client"].get("empty") for run in runs if run["client"])
        if any(run["client"] for run in runs) else None,
        "notice_ms": span(notice) if notice else None,
        "status_after_last_byte_ms": span(after) if after else None,
        "origin_completed": span([run["origin"]["completed"] for run in runs], 0)["median"]
        if runs else None,
        "origin_aborted": span([run["origin"]["aborted"] for run in runs], 0)["median"]
        if runs else None,
        "stored_bytes": first["stored"],
        "upstream_kept": any(run["upstream_kept"] for run in runs),
        "sent_before_timeout": span([run["sent_before_timeout"] for run in runs
                                     if run["sent_before_timeout"] is not None], 0)["median"]
        if any(run["sent_before_timeout"] is not None for run in runs) else None,
    }


def main() -> None:
    record = {"settings": {"client_header_timeout_s": HEADER_TIMEOUT,
                           "client_body_timeout_s": BODY_TIMEOUT,
                           "keepalive_timeout_s": KEEPALIVE_TIMEOUT,
                           "send_timeout_s": SEND_TIMEOUT,
                           "proxy_read_timeout_s": PROXY_TIMEOUT,
                           "slow_upstream_s": SLOW_UPSTREAM,
                           "big_body_bytes": BIG_BODY,
                           "runs_each": RUNS},
              "scenarios": {}}
    for name in SCENARIOS:
        runs = []
        for _ in range(RUNS):
            runs.append(scenario(name))
        record["scenarios"][name] = {"summary": summarise(runs), "runs": runs}
        summary = record["scenarios"][name]["summary"]
        print(f"{name:<26} status={summary['statuses']} lines={summary['lines_per_run']} "
              f"client={summary['client_status']} bytes={summary['client_bytes']} "
              f"notice={summary['notice_ms']} errors={summary['errors']}")
    write("02_endings", record)


if __name__ == "__main__":
    main()
