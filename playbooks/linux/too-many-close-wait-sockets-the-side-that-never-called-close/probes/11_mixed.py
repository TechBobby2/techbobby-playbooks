"""One held CLOSE_WAIT row beside fifty unaccepted backlog rows on the same port.

    python3 probes/11_mixed.py     # writes results/11_mixed.json

A listener accepts one connection and keeps it: the client sends two bytes and closes, so
the accepted socket sits in CLOSE_WAIT with a non-zero inode (one owned row). Fifty more
clients connect to the same listener, send two bytes and close while accept() is never
called again: those connections wait in the accept queue as CLOSE_WAIT rows with inode 0.
closewait.parse_proc_net_tcp, find_owners and diagnose run against the live table and must
return verdict mixed with one owned row and fifty unowned accept-queue rows.
"""
from __future__ import annotations

import json
import os
import pathlib
import platform
import socket
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402

OUT = ROOT / "results" / "11_mixed.json"
RUNS = 3
BACKLOG = 50
LISTEN_BACKLOG = 64
SETTLE_S = 0.15
POLL_S = 0.02
LIMIT_S = 3.0


def close_all(*objs) -> None:
    for obj in objs:
        try:
            obj.close()
        except OSError:
            pass


def wait_for(port: int, wanted: int) -> tuple[list, float]:
    started = time.monotonic()
    rows: list = []
    while time.monotonic() - started < LIMIT_S:
        rows = cw.parse_proc_net_tcp()
        waiting = [row for row in rows
                   if row.local_port == port and row.state == "CLOSE_WAIT"]
        if len(waiting) >= wanted:
            return waiting, time.monotonic() - started
        time.sleep(POLL_S)
    return [row for row in rows if row.local_port == port and row.state == "CLOSE_WAIT"], \
        time.monotonic() - started


def one_run() -> dict:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(LISTEN_BACKLOG)
    port = listener.getsockname()[1]

    # One accepted connection, kept open: its row has a non-zero inode.
    held_client = socket.create_connection(("127.0.0.1", port), timeout=2)
    held_client.settimeout(2)
    conn, _ = listener.accept()
    conn.settimeout(2)
    held_client.sendall(b"hi")
    held_client.close()

    # Fifty connections the listener never accepts: inode 0 in the accept queue.
    backlog_clients = []
    for _ in range(BACKLOG):
        client = socket.create_connection(("127.0.0.1", port), timeout=2)
        client.settimeout(2)
        client.sendall(b"hi")
        client.close()
        backlog_clients.append(client)
    time.sleep(SETTLE_S)

    waiting, waited_s = wait_for(port, BACKLOG + 1)
    rows = cw.parse_proc_net_tcp()
    report = cw.diagnose(rows, port=port)

    owned_rows = [row for row in waiting if row.inode != 0]
    backlog_rows = [row for row in waiting if row.inode == 0]
    owned = report["owned"]
    unowned = report["unowned"]
    owner = None
    if owned_rows and owned:
        pid, comm, fd = owned[0]["owners"][0]
        inode = owned_rows[0].inode
        try:
            matches = os.readlink(f"/proc/self/fd/{fd}") == f"socket:[{inode}]"
        except OSError:
            matches = False
        owner = {"pid_is_self": pid == os.getpid(), "comm": comm, "fd": fd,
                 "inode": inode, "fd_matches_inode": matches,
                 "find_owners": [list(entry) for entry in cw.find_owners(inode)]}

    listen_rows = [row for row in rows
                   if row.local_port == port and row.state == "LISTEN"]
    client_rows = [row for row in rows
                   if row.remote_port == port and row.local_port != port]
    result = {
        "port": port,
        "waited_s": round(waited_s, 3),
        "server_close_wait_rows": len(waiting),
        "held_rows": len(owned_rows),
        "inode_zero_rows": len(backlog_rows),
        "accept_queue_rows": sum(1 for entry in unowned if entry["accept_queue"]),
        "owned": len(owned),
        "unowned": len(unowned),
        "verdict": report["verdict"],
        "note": report["note"],
        "listening": report["listening"],
        "listen_rows": len(listen_rows),
        "listen_port_present": bool(listen_rows),
        "counts": report["counts"],
        "client_rows": len(client_rows),
        "client_fin_wait2_rows": sum(1 for row in client_rows if row.state == "FIN_WAIT2"),
        "owner": owner,
        "all_unowned_inode_zero": all(entry["inode"] == 0 for entry in unowned),
        "all_unowned_accept_queue": all(entry["accept_queue"] for entry in unowned),
    }

    # Close the held socket and the listener; the CLOSE_WAIT rows must be gone.
    close_all(conn, listener)
    gone_at = time.monotonic()
    remaining = len(waiting)
    while time.monotonic() - gone_at < LIMIT_S:
        time.sleep(POLL_S)
        remaining = len([row for row in cw.parse_proc_net_tcp()
                         if row.local_port == port and row.state == "CLOSE_WAIT"])
        if remaining == 0:
            break
    result["after_close_rows"] = remaining
    result["after_close_s"] = round(time.monotonic() - gone_at, 3)
    for client in backlog_clients:
        close_all(client)
    return result


def signature(row: dict) -> str:
    return json.dumps({
        "server_close_wait_rows": row["server_close_wait_rows"],
        "held_rows": row["held_rows"],
        "inode_zero_rows": row["inode_zero_rows"],
        "accept_queue_rows": row["accept_queue_rows"],
        "owned": row["owned"],
        "unowned": row["unowned"],
        "verdict": row["verdict"],
        "listen_port_present": row["listen_port_present"],
        "all_unowned_inode_zero": row["all_unowned_inode_zero"],
        "all_unowned_accept_queue": row["all_unowned_accept_queue"],
        "after_close_rows": row["after_close_rows"],
    }, sort_keys=True)


def main() -> None:
    runs = [one_run() for _ in range(RUNS)]
    signatures = [signature(row) for row in runs]
    first = runs[0]
    record = {
        "meta": {
            "runs": RUNS, "backlog": BACKLOG, "listen_backlog": LISTEN_BACKLOG,
            "settle_ms": int(SETTLE_S * 1000), "poll_ms": int(POLL_S * 1000),
            "limit_s": LIMIT_S, "kernel": platform.release(),
            "python": platform.python_version(),
            "somaxconn": int(pathlib.Path("/proc/sys/net/core/somaxconn").read_text().strip()),
        },
        "runs": runs,
        "identical_runs": sum(1 for sig in signatures if sig == signatures[0]),
        "port": first["port"],
        "server_close_wait_rows": first["server_close_wait_rows"],
        "held_rows": first["held_rows"],
        "inode_zero_rows": first["inode_zero_rows"],
        "accept_queue_rows": first["accept_queue_rows"],
        "owned": first["owned"],
        "unowned": first["unowned"],
        "verdict": first["verdict"],
        "note": first["note"],
        "listening": first["listening"],
        "after_close_rows": first["after_close_rows"],
        "owner": first["owner"],
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"mixed: verdict={first['verdict']} owned={first['owned']} unowned={first['unowned']} "
          f"CLOSE_WAIT rows={first['server_close_wait_rows']} inode0={first['inode_zero_rows']} "
          f"accept_queue={first['accept_queue_rows']} listen={first['listen_port_present']} "
          f"identical={record['identical_runs']}/{RUNS} after_close={first['after_close_rows']}")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
