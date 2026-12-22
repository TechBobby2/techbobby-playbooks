"""Watch three orphaned FIN_WAIT2 rows and three TIME_WAIT rows until they expire (~60 s).

    python3 probes/05_orphan.py     # writes results/05_orphan.json, takes about 70 s

Six loopback connections are opened at t=0 on this host (tcp_fin_timeout =
/proc/sys/net/ipv4/tcp_fin_timeout), three of each kind:

  fin_wait2  client sends 2 bytes and closes; the server reads the EOF (b'') and keeps the
             socket open -> server CLOSE_WAIT (inode held), client FIN_WAIT2 (orphan, inode 0)
  time_wait  client sends 2 bytes and closes; the server reads the EOF and closes
             -> server gone, client TIME_WAIT (inode 0)

Each connection's expiry is timed from its own client close() and polled every POLL_S from
50 s on until the client row disappears. The connections are closed STAGGER_S apart so the
three values are independent timings; the record holds the three values, their median and
their min-max range for each row type.
"""
from __future__ import annotations

import json
import pathlib
import statistics
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402
import harness  # noqa: E402

OUT = ROOT / "results" / "05_orphan.json"
CONNECTIONS = 3
POLL_S = 0.05
SAMPLE_AT_S = (1.0, 30.0)
POLL_FROM_S = 50.0
STAGGER_S = 0.4
LIMIT_S = 75.0


def read_state(sp: int, cp: int) -> dict:
    rows = cw.parse_proc_net_tcp()
    server, client = cw.find_pair(rows, sp, cp)

    def one(entries: list) -> str:
        return entries[0].state if entries else "none"

    return {"server": one(server), "client": one(client)}


def open_pair(hold: bool) -> dict:
    """One connection; the client sends 2 bytes and closes after all pairs are open."""
    listener, sp, client, conn, cp = harness._open()
    eof = threading.Event()
    done = threading.Event()

    def reader() -> None:
        try:
            while conn.recv(65536):
                pass
        except OSError:
            pass
        eof.set()
        if not hold:
            try:
                conn.close()
            except OSError:
                pass
        done.set()

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    return {"listener": listener, "sp": sp, "client": client, "conn": conn, "cp": cp,
            "thread": thread, "eof": eof, "done": done}


def main() -> None:
    fin_timeout = pathlib.Path("/proc/sys/net/ipv4/tcp_fin_timeout").read_text().strip()

    pairs = []
    for _ in range(CONNECTIONS):
        pairs.append({"kind": "fin_wait2", **open_pair(True)})
        pairs.append({"kind": "time_wait", **open_pair(False)})

    start = time.perf_counter()
    for pair in pairs:
        pair["client"].sendall(b"hi")
    for index, pair in enumerate(pairs):
        if index:
            time.sleep(STAGGER_S)
        pair["client"].close()
        pair["closed"] = time.perf_counter()
    for pair in pairs:
        pair["eof"].wait(2)
        pair["done"].wait(2)

    for pair in pairs:
        pair["at"] = {}
        pair["gone"] = None

    while True:
        now = time.perf_counter() - start
        for mark in SAMPLE_AT_S:
            key = f"at_{int(mark)}s"
            if now >= mark:
                for pair in pairs:
                    if key not in pair["at"]:
                        pair["at"][key] = read_state(pair["sp"], pair["cp"])
        if now >= POLL_FROM_S:
            break
        time.sleep(0.05)

    while time.perf_counter() - start < LIMIT_S:
        pending = [pair for pair in pairs if pair["gone"] is None]
        if not pending:
            break
        rows = cw.parse_proc_net_tcp()
        for pair in pending:
            server, client = cw.find_pair(rows, pair["sp"], pair["cp"])
            if not client:
                pair["gone"] = round(time.perf_counter() - pair["closed"], 2)
        time.sleep(POLL_S)

    for pair in pairs:
        pair["at_end"] = read_state(pair["sp"], pair["cp"])

    def collect(kind: str) -> dict:
        group = [pair for pair in pairs if pair["kind"] == kind]
        values = [pair["gone"] for pair in group]
        complete = [value for value in values if value is not None]
        first = group[0]
        entry = {
            "connections": CONNECTIONS,
            "at_1s": first["at"].get("at_1s"),
            "at_30s": first["at"].get("at_30s"),
            "gone_at_s": values,
            "median": round(statistics.median(complete), 2) if complete else None,
            "min": min(complete) if complete else None,
            "max": max(complete) if complete else None,
            "at_end": first["at_end"],
            "identical_runs": sum(1 for pair in group
                                  if pair["at"] == first["at"]
                                  and pair["at_end"] == first["at_end"]),
        }
        return entry

    fin = collect("fin_wait2")
    tw = collect("time_wait")
    record = {
        "meta": {"tcp_fin_timeout": int(fin_timeout), "poll_s": POLL_S,
                 "connections_per_type": CONNECTIONS, "stagger_s": STAGGER_S,
                 "sample_at_s": list(SAMPLE_AT_S),
                 "timed_from": "each connection's client close()"},
        "fin_wait2": fin,
        "time_wait": tw,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for pair in pairs:
        harness._close(pair["conn"], pair["listener"])
        pair["thread"].join(0.5)
    print(json.dumps(record, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
