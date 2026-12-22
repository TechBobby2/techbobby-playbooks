"""Attempt the IPv6 loopback cell (/proc/net/tcp6) and record what this host allows.

    python3 probes/09_ipv6.py     # writes results/09_ipv6.json

The article's IPv4 cells read /proc/net/tcp. This probe tries the same pair on ::1 with an
AF_INET6 socket, three times, and reads the IPv6 rows straight from /proc/net/tcp6 by port
(closewait.parse_proc_net_tcp reads the IPv4 file only). When the kernel has no IPv6 in this
container the record says so: tcp6_exists, family_supported and the error text.
"""
from __future__ import annotations

import errno
import json
import pathlib
import socket
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_ipv6.json"
ATTEMPTS = 3
SETTLE_S = 0.15
TCP6 = pathlib.Path("/proc/net/tcp6")


def tcp6_rows() -> list[dict]:
    """The raw /proc/net/tcp6 rows: local port, remote port, state code, inode."""
    rows = []
    with open(TCP6, encoding="ascii") as handle:
        next(handle, None)
        for line in handle:
            parts = line.split()
            if len(parts) < 10:
                continue
            local = parts[1].rsplit(":", 1)[1]
            remote = parts[2].rsplit(":", 1)[1]
            rows.append({"local_port": int(local, 16), "remote_port": int(remote, 16),
                         "state": parts[3], "inode": int(parts[9])})
    return rows


def find_pair(rows: list[dict], server_port: int, client_port: int) -> tuple[list[dict], list[dict]]:
    server = [row for row in rows
              if row["local_port"] == server_port and row["remote_port"] == client_port]
    client = [row for row in rows
              if row["local_port"] == client_port and row["remote_port"] == server_port]
    return server, client


def states(rows: list[dict]) -> dict:
    return {"state": rows[0]["state"] if rows else "none",
            "inode": rows[0]["inode"] if rows else 0,
            "inode_zero": (rows[0]["inode"] == 0) if rows else None}


def one_attempt() -> dict:
    listener = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("::1", 0))
    listener.listen(4)
    server_port = listener.getsockname()[1]
    client = socket.create_connection(("::1", server_port), timeout=2)
    client.settimeout(2)
    conn, _ = listener.accept()
    conn.settimeout(2)
    client_port = client.getsockname()[1]
    client.sendall(b"hi")
    client.close()
    time.sleep(SETTLE_S)
    server, client_rows = find_pair(tcp6_rows(), server_port, client_port)
    during = {"server": states(server), "client": states(client_rows)}
    conn.close()
    listener.close()
    time.sleep(SETTLE_S)
    return {"during": during}


def main() -> None:
    record: dict = {
        "meta": {"attempts": ATTEMPTS, "settle_ms": int(SETTLE_S * 1000),
                 "tcp6_path": str(TCP6), "closewait_reads_tcp6": False},
        "available": False,
        "attempts": [],
        "error": None,
    }
    socket_attempts = []
    for index in range(ATTEMPTS):
        try:
            probe = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            probe.close()
            socket_attempts.append({"attempt": index + 1, "ok": True, "error": None})
        except OSError as exc:
            text = f"{type(exc).__name__}({exc.errno}): {exc.strerror}"
            socket_attempts.append({"attempt": index + 1, "ok": False, "error": text})
            if record["error"] is None:
                record["error"] = text
            record["errno"] = exc.errno
            record["errno_name"] = errno.errorcode.get(exc.errno)
    record["attempts"] = socket_attempts
    record["family_supported"] = any(item["ok"] for item in socket_attempts)
    record["tcp6_exists"] = TCP6.exists()
    record["measured"] = False
    if record["family_supported"] and record["tcp6_exists"]:
        try:
            record["cells"] = [one_attempt() for _ in range(ATTEMPTS)]
            record["measured"] = True
            record["available"] = True
        except OSError as exc:
            record["error"] = f"{type(exc).__name__}({exc.errno}): {exc.strerror}"
            record["errno"] = exc.errno
            record["errno_name"] = errno.errorcode.get(exc.errno)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
