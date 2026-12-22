"""What ends a CLOSE_WAIT row while its descriptor is still open: three events, 7 runs each.

    python3 probes/10_cw_end.py     # writes results/10_cw_end.json

    peer_rst            client shutdown(SHUT_WR) -> server CLOSE_WAIT (client FIN_WAIT2 with
                        its fd held); the client then sets SO_LINGER(1, 0) and closes (RST);
                        150 ms later both rows are gone and the server fd is still open
    server_shutdown_wr  client close() -> server CLOSE_WAIT, client FIN_WAIT2 orphan; the
                        server calls shutdown(SHUT_WR); 150 ms later the server row is gone,
                        the client is in TIME_WAIT and the server fd is still open
    keepalive_probe     the server socket has SO_KEEPALIVE (TCP_KEEPIDLE 1 s, TCP_KEEPINTVL
                        1 s, TCP_KEEPCNT 2); client close() leaves the server CLOSE_WAIT and
                        the client FIN_WAIT2 orphan. The row stays CLOSE_WAIT while the client
                        orphan answers probes, and is gone once the orphan has expired and
                        the next probe meets no peer socket. 7 connections in parallel, polled
                        every POLL_S.

None of the three is a sysctl timer: a peer RST, a local FIN and a failed keepalive probe
end the state while the descriptor stays open.
"""
from __future__ import annotations

import errno
import json
import pathlib
import shutil
import socket
import statistics
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402

OUT = ROOT / "results" / "10_cw_end.json"
RUNS = 7
SETTLE_S = 0.15
POLL_S = 0.05
LIMIT_S = 90.0
KEEPALIVE = {"idle_s": 1, "interval_s": 1, "probes": 2}
LINGER = [1, 0]


def snapshot(server_port: int, client_port: int) -> dict:
    rows = cw.parse_proc_net_tcp()
    server, client = cw.find_pair(rows, server_port, client_port)

    def one(entries: list) -> dict:
        if not entries:
            return {"state": "none", "held": False, "inode": 0}
        entry = entries[0]
        return {"state": entry.state, "held": entry.held, "inode": entry.inode}

    return {"server": one(server), "client": one(client)}


def open_pair() -> tuple[socket.socket, int, socket.socket, socket.socket, int]:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    server_port = listener.getsockname()[1]
    client = socket.create_connection(("127.0.0.1", server_port), timeout=2)
    client.settimeout(2)
    conn, _ = listener.accept()
    conn.settimeout(2)
    client_port = client.getsockname()[1]
    return listener, server_port, client, conn, client_port


def close_all(*objs) -> None:
    for obj in objs:
        try:
            obj.close()
        except OSError:
            pass


def error_name(value: int) -> str:
    return "none" if value == 0 else errno.errorcode.get(value, str(value))


def ss_close_wait(server_port: int) -> dict:
    """Run the practical command against a live CLOSE_WAIT row, netlink or not."""
    done = subprocess.run(["ss", "-tanp", "state", "close-wait"], capture_output=True,
                          text=True)
    found = [line for line in done.stdout.splitlines() if str(server_port) in line]
    return {"rc": done.returncode, "stderr": done.stderr.strip(),
            "row_found": bool(found),
            "process_shown": any("pid=" in line for line in found)}


def peer_rst() -> dict:
    listener, sp, client, conn, cp = open_pair()
    client.sendall(b"hi")
    client.shutdown(socket.SHUT_WR)
    time.sleep(SETTLE_S)
    before = snapshot(sp, cp)
    ss_check = ss_close_wait(sp)
    client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                      LINGER[0].to_bytes(4, "little") + LINGER[1].to_bytes(4, "little"))
    client.close()
    time.sleep(SETTLE_S)
    after = snapshot(sp, cp)
    fd_open = conn.fileno() != -1
    so_error = conn.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
    close_all(conn, listener)
    return {"before": before, "after": after, "server_fd_open": fd_open,
            "so_error": so_error, "so_error_name": error_name(so_error),
            "ss_close_wait": ss_check}


def server_shutdown_wr() -> dict:
    listener, sp, client, conn, cp = open_pair()
    client.sendall(b"hi")
    client.close()
    time.sleep(SETTLE_S)
    before = snapshot(sp, cp)
    conn.shutdown(socket.SHUT_WR)
    time.sleep(SETTLE_S)
    after = snapshot(sp, cp)
    fd_open = conn.fileno() != -1
    so_error = conn.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
    close_all(conn, listener)
    return {"before": before, "after": after, "server_fd_open": fd_open,
            "so_error": so_error, "so_error_name": error_name(so_error)}


def keepalive_probe() -> dict:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    sp = listener.getsockname()[1]
    pairs = []
    for _ in range(RUNS):
        client = socket.create_connection(("127.0.0.1", sp), timeout=2)
        client.settimeout(2)
        conn, _ = listener.accept()
        conn.settimeout(2)
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, KEEPALIVE["idle_s"])
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, KEEPALIVE["interval_s"])
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, KEEPALIVE["probes"])
        cp = client.getsockname()[1]
        pairs.append({"client": client, "conn": conn, "cp": cp, "closed_at": None,
                      "client_gone": None, "server_gone": None, "server_at_30s": None,
                      "server_held_at_30s": None})
        time.sleep(0.05)
    entries = []
    for pair in pairs:
        pair["client"].sendall(b"hi")
        pair["client"].close()
        pair["closed_at"] = time.monotonic()
        entries.append(pair)
    pending = {pair["cp"]: pair for pair in pairs}
    started = time.monotonic()
    thirty_seen = set()
    while pending and time.monotonic() - started < LIMIT_S:
        time.sleep(POLL_S)
        now = time.monotonic()
        rows = cw.parse_proc_net_tcp()
        for cp, pair in list(pending.items()):
            server, client = cw.find_pair(rows, sp, cp)
            if pair["server_at_30s"] is None and now - pair["closed_at"] >= 30.0:
                pair["server_at_30s"] = server[0].state if server else "none"
                pair["server_held_at_30s"] = server[0].held if server else False
                thirty_seen.add(cp)
            if client:
                continue
            if pair["client_gone"] is None:
                pair["client_gone"] = now - pair["closed_at"]
            if not server:
                pair["server_gone"] = now - pair["closed_at"]
                del pending[cp]
    results = []
    for pair in entries:
        conn = pair["conn"]
        so_error = conn.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        results.append({"client_gone_s": round(pair["client_gone"] or -1, 2),
                        "server_gone_s": round(pair["server_gone"] or -1, 2),
                        "server_at_30s": pair["server_at_30s"],
                        "server_held_at_30s": pair["server_held_at_30s"],
                        "server_fd_open": conn.fileno() != -1,
                        "so_error": so_error, "so_error_name": error_name(so_error)})
        close_all(conn)
    close_all(listener)
    server_values = [row["server_gone_s"] for row in results]
    client_values = [row["client_gone_s"] for row in results]
    return {
        "connections": len(results),
        "server_gone_s": {
            "median": round(statistics.median(server_values), 2),
            "min": min(server_values), "max": max(server_values),
            "values": server_values},
        "client_gone_s": {
            "median": round(statistics.median(client_values), 2),
            "min": min(client_values), "max": max(client_values),
            "values": client_values},
        "server_at_30s": sorted({row["server_at_30s"] for row in results}),
        "server_held_at_30s": sorted({row["server_held_at_30s"] for row in results}),
        "server_fd_open_runs": sum(1 for row in results if row["server_fd_open"]),
        "so_error": sorted({row["so_error"] for row in results}),
        "so_error_name": sorted({row["so_error_name"] for row in results}),
        "server_after_client": all(row["server_gone_s"] > row["client_gone_s"]
                                   for row in results),
        "runs": results,
    }


def shape(snapshot_value: dict) -> dict:
    return {side: [snapshot_value[side]["state"], snapshot_value[side]["held"]]
            for side in ("server", "client")}


def summarize(rows: list[dict]) -> dict:
    def signature(row: dict) -> str:
        return json.dumps({"before": shape(row["before"]), "after": shape(row["after"]),
                           "server_fd_open": row["server_fd_open"],
                           "so_error": row["so_error"], "so_error_name": row["so_error_name"],
                           "ss_close_wait": row.get("ss_close_wait")},
                          sort_keys=True)
    signatures = [signature(row) for row in rows]
    first = rows[0]
    return {"runs": len(rows), "identical_runs": sum(1 for sig in signatures
                                                       if sig == signatures[0]),
            "distinct_signatures": len(set(signatures)),
            "before": first["before"], "after": first["after"],
            "server_fd_open": first["server_fd_open"],
            "so_error": first["so_error"], "so_error_name": first["so_error_name"],
            "ss_close_wait": first.get("ss_close_wait")}


def main() -> None:
    record = {
        "meta": {"runs": RUNS, "settle_ms": int(SETTLE_S * 1000), "poll_s": POLL_S,
                 "keepalive": KEEPALIVE, "linger": LINGER,
                 "lsof_installed": shutil.which("lsof") is not None,
                 "ss_available": shutil.which("ss") is not None,
                 "tcp_fin_timeout": pathlib.Path(
                     "/proc/sys/net/ipv4/tcp_fin_timeout").read_text().strip()},
        "peer_rst": summarize([peer_rst() for _ in range(RUNS)]),
        "server_shutdown_wr": summarize([server_shutdown_wr() for _ in range(RUNS)]),
        "keepalive_probe": keepalive_probe(),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name in ("peer_rst", "server_shutdown_wr"):
        row = record[name]
        print(f"{name:18} before={row['before']['server']['state']}/"
              f"{row['before']['client']['state']} after={row['after']['server']['state']}/"
              f"{row['after']['client']['state']} fd_open={row['server_fd_open']} "
              f"so_error={row['so_error']}({row['so_error_name']}) "
              f"identical={row['identical_runs']}/{row['runs']}")
    keep = record["keepalive_probe"]
    print(f"keepalive_probe    server_gone_s median={keep['server_gone_s']['median']} "
          f"({keep['server_gone_s']['min']} to {keep['server_gone_s']['max']}) "
          f"client_gone_s median={keep['client_gone_s']['median']} "
          f"server_at_30s={keep['server_at_30s']} fd_open_runs={keep['server_fd_open_runs']} "
          f"so_error={keep['so_error']}({keep['so_error_name']})")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
