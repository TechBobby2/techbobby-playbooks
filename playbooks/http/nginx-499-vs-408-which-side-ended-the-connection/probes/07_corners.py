"""Four endings that look like the others and are not: a half-close, a split head, a second
request on a 408'd connection, and two requests on one connection.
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

RUNS = 5
SLOW = 2.0
HEAD = b"GET / HTTP/1.1\r\nHost: edge.test\r\n\r\n"


def read_all(sock: socket.socket, timeout: float = 4.0) -> dict:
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


def read_response(sock: socket.socket, timeout: float = 3.0) -> dict:
    """One response, up to its Content-Length, leaving the connection open."""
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
    return {"bytes": len(body), "status": status, "outcome": "read"}


def case(name: str) -> dict:
    delay = SLOW if name == "half_close" else 0.0
    origin = Origin(delay=delay, body_bytes=2000).start()
    edge = Edge(upstream=origin.address, client_header_timeout=1.0, client_body_timeout=1.0,
                keepalive_timeout=1.5, send_timeout=1.0, proxy_read_timeout=4.0).start()
    sock = socket.create_connection(("127.0.0.1", edge.port), timeout=6)
    view: dict = {}
    second: dict = {}
    try:
        if name == "half_close":
            sock.sendall(HEAD)
            time.sleep(0.1)
            sock.shutdown(socket.SHUT_WR)
            view = read_all(sock, timeout=3.0)
        elif name == "split_head_under":
            sock.sendall(HEAD[:12])
            time.sleep(0.6)
            sock.sendall(HEAD[12:])
            view = read_all(sock, timeout=3.0)
        elif name == "after_408":
            sock.sendall(b"GET / HT")
            view = read_all(sock, timeout=3.0)
            try:
                sock.sendall(HEAD)
                second = read_all(sock, timeout=2.0)
            except OSError as exc:
                second = {"error": type(exc).__name__}
        elif name == "keepalive_two":
            answers = []
            for _ in range(2):
                sock.sendall(HEAD)
                answers.append(read_response(sock))
            view = {"bytes": sum(answer["bytes"] for answer in answers),
                    "status": answers[-1]["status"], "outcome": "keepalive"}
            sock.close()
        else:
            raise SystemExit(f"unknown case {name}")
    finally:
        time.sleep(0.4)
        access = list(edge.access)
        errors = [row["message"] for row in edge.error_log]
        edge.stop()
        origin.stop()
        try:
            sock.close()
        except OSError:
            pass
    return {"statuses": [row["status"] for row in access], "client": view, "second": second,
            "errors": errors, "lines": len(access)}


CASES = ["half_close", "split_head_under", "after_408", "keepalive_two"]


def main() -> None:
    record = {"cases": {}}
    for name in CASES:
        runs = [case(name) for _ in range(RUNS)]
        summary = {
            "statuses": sorted({str(status) for run in runs for status in run["statuses"]}),
            "lines": sorted({run["lines"] for run in runs}),
            "client_status": sorted({str(run["client"].get("status")) for run in runs}),
            "client_bytes": span([run["client"].get("bytes", 0) for run in runs])["median"],
            "second": sorted({str(run["second"]) for run in runs}),
            "errors": sorted({message for run in runs for message in run["errors"]}),
        }
        record["cases"][name] = {"summary": summary, "runs": runs}
        print(f"{name:<18} status={summary['statuses']} lines={summary['lines']} "
              f"client={summary['client_status']} bytes={summary['client_bytes']} "
              f"second={summary['second']} errors={summary['errors']}")
    write("07_corners", record)


if __name__ == "__main__":
    main()
