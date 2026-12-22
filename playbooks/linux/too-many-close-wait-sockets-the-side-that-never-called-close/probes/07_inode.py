"""Check what the inode column prints: a held FIN_WAIT2 row vs a TIME_WAIT row with its fd open.

    python3 probes/07_inode.py     # writes results/07_inode.json, 3 runs
"""
from __future__ import annotations

import json
import os
import pathlib
import socket
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402
import harness  # noqa: E402

OUT = ROOT / "results" / "07_inode.json"
RUNS = 3


def one_run() -> dict:
    listener, sp, client, conn, cp = harness._open()
    conn.shutdown(socket.SHUT_WR)
    time.sleep(harness.SETTLE_S)
    rows = cw.parse_proc_net_tcp()
    server, _client = cw.find_pair(rows, sp, cp)
    finwait2 = server[0]
    fd_link = os.readlink(f"/proc/self/fd/{conn.fileno()}")
    during = {
        "server_state": finwait2.state,
        "row_inode_nonzero": finwait2.inode != 0,
        "row_inode_matches_fd": fd_link == f"socket:[{finwait2.inode}]",
    }
    client.close()
    time.sleep(harness.SETTLE_S)
    rows = cw.parse_proc_net_tcp()
    server, _client = cw.find_pair(rows, sp, cp)
    timewait = server[0]
    fd_link_after = os.readlink(f"/proc/self/fd/{conn.fileno()}")
    after = {
        "server_state": timewait.state,
        "row_inode_zero": timewait.inode == 0,
        "fd_open": conn.fileno() >= 0,
        "fd_kept_same_socket": fd_link_after == f"socket:[{finwait2.inode}]",
        "held_flag": timewait.held,
    }
    harness._close(conn, listener)
    return {"during": during, "after": after}


def main() -> None:
    runs = [one_run() for _ in range(RUNS)]
    first = runs[0]
    record = {
        "meta": {"runs": RUNS},
        "during": first["during"],
        "after": first["after"],
        "identical_runs": sum(1 for run in runs if run == first),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in ("during", "after", "identical_runs")}, indent=1))


if __name__ == "__main__":
    main()
