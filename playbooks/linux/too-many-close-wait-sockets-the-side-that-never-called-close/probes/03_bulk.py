"""Hold BULK loopback connections in CLOSE_WAIT and count rows, descriptors and owners.

    python3 probes/03_bulk.py     # writes results/03_bulk.json

One run opens 200 connections that the server accepts and never reads or closes, counts the
server-side CLOSE_WAIT rows, the client-side FIN_WAIT2 rows and the descriptors the process
holds, looks up the owner of one CLOSE_WAIT inode, closes the sockets without reading (RST),
then repeats with a read-to-EOF and close (clean close, which leaves TIME_WAIT).
"""
from __future__ import annotations

import json
import os
import pathlib
import socket
import sys
import time
from collections import Counter

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402

OUT = ROOT / "results" / "03_bulk.json"
BULK = 200
RUNS = 3
SETTLE_S = 0.3


def fd_count() -> int:
    return len(os.listdir("/proc/self/fd"))


def listener() -> tuple[socket.socket, int]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(512)
    return sock, sock.getsockname()[1]


def connect_batch(sock: socket.socket) -> list[socket.socket]:
    accepted = []
    for _ in range(BULK):
        client = socket.create_connection(("127.0.0.1", sock.getsockname()[1]), timeout=2)
        client.sendall(b"hi")
        client.close()
        conn, _ = sock.accept()
        conn.settimeout(2)
        accepted.append(conn)
    return accepted


def count_port(server_port: int) -> dict:
    rows = cw.parse_proc_net_tcp()
    server = Counter(row.state for row in rows if row.local_port == server_port)
    client = Counter(row.state for row in rows
                     if row.remote_port == server_port and row.local_port != server_port)
    return {"server": dict(server), "client": dict(client)}


def one_run() -> dict:
    # --- batch A: close without reading (RST)
    sock, sp = listener()
    base_fds = fd_count()
    accepted = connect_batch(sock)
    time.sleep(SETTLE_S)
    leak_a = count_port(sp)
    fds_leak_a = fd_count() - base_fds
    rows = cw.parse_proc_net_tcp()
    waiting = [row for row in rows if row.local_port == sp and row.state == "CLOSE_WAIT"]
    owners = cw.find_owners(waiting[0].inode) if waiting else []
    owner = {"pid": owners[0][0] if owners else None,
             "comm": owners[0][1] if owners else None,
             "fd": owners[0][2] if owners else None,
             "is_self": bool(owners) and owners[0][0] == os.getpid()}
    first_fd = owners[0][2] if owners else None
    owner["fd_holds_inode"] = (
        first_fd is not None
        and os.readlink(f"/proc/self/fd/{first_fd}") == f"socket:[{waiting[0].inode}]")
    for conn in accepted:
        conn.close()
    time.sleep(SETTLE_S)
    after_rst = count_port(sp)
    fds_after_rst = fd_count() - base_fds
    sock.close()
    time.sleep(0.05)

    # --- batch B: read to EOF, then close (clean close -> client-side TIME_WAIT)
    sock, sp = listener()
    base_fds = fd_count()
    accepted = connect_batch(sock)
    time.sleep(SETTLE_S)
    leak_b = count_port(sp)
    fds_leak_b = fd_count() - base_fds
    for conn in accepted:
        try:
            while conn.recv(65536):
                pass
        except OSError:
            pass
        conn.close()
    time.sleep(SETTLE_S)
    after_clean = count_port(sp)
    fds_after_clean = fd_count() - base_fds
    sock.close()
    time.sleep(0.05)

    return {
        "leak_rst": {"rows": leak_a, "fds": fds_leak_a, "owner": owner},
        "after_rst_close": {"rows": after_rst, "fds": fds_after_rst},
        "leak_clean": {"rows": leak_b, "fds": fds_leak_b},
        "after_clean_close": {"rows": after_clean, "fds": fds_after_clean},
    }


def main() -> None:
    runs = [one_run() for _ in range(RUNS)]
    first = runs[0]
    stable = [
        {"leak_rst": {"rows": r["leak_rst"]["rows"], "fds": r["leak_rst"]["fds"],
                      "owner_comm": r["leak_rst"]["owner"]["comm"],
                      "owner_is_self": r["leak_rst"]["owner"]["is_self"],
                      "owner_fd_holds_inode": r["leak_rst"]["owner"]["fd_holds_inode"]},
         "after_rst_close": r["after_rst_close"],
         "leak_clean": r["leak_clean"],
         "after_clean_close": r["after_clean_close"]}
        for r in runs
    ]
    identical_runs = sum(1 for row in stable if row == stable[0])
    record = {
        "meta": {"bulk": BULK, "runs": RUNS, "settle_ms": int(SETTLE_S * 1000),
                 "socket_pairs": BULK * RUNS * 2},
        "run": {
            "leak_rst": {
                "server_close_wait": first["leak_rst"]["rows"]["server"].get("CLOSE_WAIT", 0),
                "client_fin_wait2": first["leak_rst"]["rows"]["client"].get("FIN_WAIT2", 0),
                "client_states": first["leak_rst"]["rows"]["client"],
                "fds_added": first["leak_rst"]["fds"],
                "owner_pid": first["leak_rst"]["owner"]["pid"],
                "owner_comm": first["leak_rst"]["owner"]["comm"],
                "owner_fd": first["leak_rst"]["owner"]["fd"],
                "owner_is_self": first["leak_rst"]["owner"]["is_self"],
                "owner_fd_holds_inode": first["leak_rst"]["owner"]["fd_holds_inode"],
            },
            "after_rst_close": {
                "server_close_wait": first["after_rst_close"]["rows"]["server"].get("CLOSE_WAIT", 0),
                "client_fin_wait2": first["after_rst_close"]["rows"]["client"].get("FIN_WAIT2", 0),
                "server_states": first["after_rst_close"]["rows"]["server"],
                "client_states": first["after_rst_close"]["rows"]["client"],
                "fds_added": first["after_rst_close"]["fds"],
            },
            "leak_clean": {
                "server_close_wait": first["leak_clean"]["rows"]["server"].get("CLOSE_WAIT", 0),
                "client_fin_wait2": first["leak_clean"]["rows"]["client"].get("FIN_WAIT2", 0),
                "fds_added": first["leak_clean"]["fds"],
            },
            "after_clean_close": {
                "client_time_wait": first["after_clean_close"]["rows"]["client"].get("TIME_WAIT", 0),
                "server_close_wait": first["after_clean_close"]["rows"]["server"].get("CLOSE_WAIT", 0),
                "server_states": first["after_clean_close"]["rows"]["server"],
                "client_states": first["after_clean_close"]["rows"]["client"],
                "fds_added": first["after_clean_close"]["fds"],
            },
        },
        "runs_identical": identical_runs == RUNS,
        "identical_runs": identical_runs,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
