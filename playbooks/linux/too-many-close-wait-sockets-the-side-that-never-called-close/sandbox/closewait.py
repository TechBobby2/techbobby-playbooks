"""Read TCP socket states from /proc/net/tcp and name what holds a socket open.

Standard library only. One function per question an operator asks during an incident:

    parse_proc_net_tcp()          every row of /proc/net/tcp as a Row
    state_counts(rows)            how many sockets sit in each state
    find_pair(rows, server_port, client_port)   the two endpoints of one connection
    find_owners(inode)            the (pid, command, fd) that holds a socket inode (run as root)
    diagnose(rows, port)          verdict for the CLOSE_WAIT sockets on a port
"""
from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass

STATE_NAMES = {
    "01": "ESTABLISHED",
    "02": "SYN_SENT",
    "03": "SYN_RECV",
    "04": "FIN_WAIT1",
    "05": "FIN_WAIT2",
    "06": "TIME_WAIT",
    "07": "CLOSE",
    "08": "CLOSE_WAIT",
    "09": "LAST_ACK",
    "0A": "LISTEN",
    "0B": "CLOSING",
}
# Linux prints inode 0 for a TIME_WAIT row even while the descriptor is still open.
NO_FD_STATES = frozenset({"TIME_WAIT"})


@dataclass(frozen=True)
class Row:
    local_ip: str
    local_port: int
    remote_ip: str
    remote_port: int
    state: str
    tx_queue: int
    rx_queue: int
    uid: int
    inode: int
    timeout: int

    @property
    def held(self) -> bool:
        """True when the row names a socket inode a process may still hold as an fd."""
        return self.inode != 0 and self.state not in NO_FD_STATES


def _ip4(text: str) -> str:
    raw = bytes.fromhex(text)
    return str(ipaddress.IPv4Address(raw[::-1]))


def _queue(text: str) -> tuple[int, int]:
    tx, rx = text.split(":")
    return int(tx, 16), int(rx, 16)


def parse_proc_net_tcp(path: str = "/proc/net/tcp") -> list[Row]:
    """Parse /proc/net/tcp (IPv4). /proc/net/tcp6 has the same columns and is not read."""
    rows = []
    with open(path, encoding="ascii") as handle:
        next(handle, None)
        for line in handle:
            parts = line.split()
            if len(parts) < 10:
                continue
            local_hex, local_port = parts[1].split(":")
            remote_hex, remote_port = parts[2].split(":")
            tx, rx = _queue(parts[4])
            rows.append(Row(
                local_ip=_ip4(local_hex), local_port=int(local_port, 16),
                remote_ip=_ip4(remote_hex), remote_port=int(remote_port, 16),
                state=STATE_NAMES.get(parts[3], parts[3]),
                tx_queue=tx, rx_queue=rx, uid=int(parts[7]),
                inode=int(parts[9]), timeout=int(parts[8]),
            ))
    return rows


def state_counts(rows: list[Row] | None = None) -> dict[str, int]:
    rows = parse_proc_net_tcp() if rows is None else rows
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.state] = counts.get(row.state, 0) + 1
    return counts


def find_pair(rows: list[Row], server_port: int,
              client_port: int) -> tuple[list[Row], list[Row]]:
    """Return (server endpoint rows, client endpoint rows) for one loopback connection."""
    server = [row for row in rows
              if row.local_port == server_port and row.remote_port == client_port]
    client = [row for row in rows
              if row.local_port == client_port and row.remote_port == server_port]
    return server, client


def find_owners(inode: int, proc_root: str = "/proc") -> list[tuple[int, str, int]]:
    """Every (pid, command, fd) under proc_root whose descriptor points at socket:[inode].

    Run as root (sudo): an ordinary user cannot read /proc/<pid>/fd of another user's
    process, so its descriptors are skipped and a held socket can look like an orphan.
    """
    if inode == 0:
        return []
    needle = f"socket:[{inode}]"
    found = []
    try:
        names = os.listdir(proc_root)
    except OSError:
        return []
    for name in names:
        if not name.isdigit():
            continue
        pid = int(name)
        try:
            with open(f"{proc_root}/{pid}/comm", encoding="utf-8") as handle:
                comm = handle.read().strip()
            fds = os.listdir(f"{proc_root}/{pid}/fd")
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(f"{proc_root}/{pid}/fd/{fd}") == needle:
                    found.append((pid, comm, int(fd)))
            except OSError:
                continue
    return found


VERDICT_NOTES = {
    "no_close_wait": "no CLOSE_WAIT row on the port",
    "app_holds_socket": "a process holds the CLOSE_WAIT socket; see owned",
    "unaccepted_backlog": (
        "CLOSE_WAIT with inode 0 on a port with a LISTEN socket: the connection waits in "
        "the listener's accept queue (accept() has not been called), or the holder is "
        "outside this /proc scan"),
    "mixed": (
        "CLOSE_WAIT rows with a visible owner and rows without one: close the owned "
        "descriptors first, then check accept() and the rows whose owner is outside this "
        "/proc scan"),
    "orphan_close_wait": (
        "CLOSE_WAIT with no owner in this /proc scan: check another network namespace or "
        "a holder outside this scan"),
}


def diagnose(rows: list[Row] | None = None, port: int | None = None,
             proc_root: str = "/proc") -> dict:
    """Sum the states on a port and say whether a process or the kernel holds each socket.

    A CLOSE_WAIT row whose inode is 0 on a port that still has a LISTEN socket is a
    connection waiting in the listener's accept queue (accept() has not been called), or a
    holder outside this /proc scan: the verdict is unaccepted_backlog. When one port has
    both owned rows and unowned rows, the verdict is mixed so neither list is dropped.
    """
    rows = parse_proc_net_tcp() if rows is None else rows
    if port is not None:
        rows = [row for row in rows if port in (row.local_port, row.remote_port)]
    counts = state_counts(rows)
    listening = sorted({row.local_port for row in rows if row.state == "LISTEN"})
    waiting = [row for row in rows if row.state == "CLOSE_WAIT"]
    owned, unowned = [], []
    for row in waiting:
        owners = find_owners(row.inode, proc_root)
        entry = {"local": f"{row.local_ip}:{row.local_port}",
                 "remote": f"{row.remote_ip}:{row.remote_port}",
                 "inode": row.inode, "owners": owners}
        if owners:
            owned.append(entry)
        else:
            entry["accept_queue"] = row.inode == 0 and row.local_port in listening
            unowned.append(entry)
    if not waiting:
        verdict = "no_close_wait"
    elif owned and unowned:
        verdict = "mixed"
    elif owned:
        verdict = "app_holds_socket"
    elif any(entry["accept_queue"] for entry in unowned):
        verdict = "unaccepted_backlog"
    else:
        verdict = "orphan_close_wait"
    return {"counts": counts, "verdict": verdict, "owned": owned, "unowned": unowned,
            "listening": listening, "note": VERDICT_NOTES[verdict]}
