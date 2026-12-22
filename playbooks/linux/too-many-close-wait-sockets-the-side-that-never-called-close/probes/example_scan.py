"""Print what closewait reports for one loopback pair this process holds in CLOSE_WAIT.

    python3 probes/example_scan.py     # used by probes/06_example.py to record the output
"""
from __future__ import annotations

import pathlib
import socket
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))
sys.path.insert(0, str(HERE))

import closewait as cw  # noqa: E402
import harness  # noqa: E402


def describe(label: str, server_port: int, client_port: int) -> None:
    rows = cw.parse_proc_net_tcp()
    server, client = cw.find_pair(rows, server_port, client_port)

    def side(entries: list) -> str:
        if not entries:
            return "none"
        return f"{entries[0].state} held={str(entries[0].held).lower()}"

    report = cw.diagnose(rows, port=server_port)
    counts = " ".join(f"{name}={count}" for name, count in sorted(report["counts"].items()))
    print(f"{label}: server={side(server)} client={side(client)}")
    print(f"  counts on port: {counts}")
    print(f"  diagnose: verdict={report['verdict']} owned={len(report['owned'])} "
          f"unowned={len(report['unowned'])}")
    if report["owned"]:
        pid, comm, fd = report["owned"][0]["owners"][0]
        inode = report["owned"][0]["inode"]
        import os
        matches = os.readlink(f"/proc/self/fd/{fd}") == f"socket:[{inode}]"
        print(f"  owner: comm={comm} pid_is_self={str(pid == os.getpid()).lower()} "
              f"fd_matches_inode={str(matches).lower()}")


def main() -> None:
    listener, sp, client, conn, cp = harness._open()
    done = threading.Event()

    def reader() -> None:
        try:
            while conn.recv(65536):
                pass
        except OSError:
            pass
        done.set()

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    client.sendall(b"hi")
    client.close()
    done.wait(2)
    time.sleep(harness.SETTLE_S)
    describe("after client close", sp, cp)
    conn.close()
    time.sleep(harness.SETTLE_S)
    describe("after server close", sp, cp)
    harness._close(listener)
    thread.join(0.5)

    # Third: a connection the server never accepted, with inode 0 in the accept queue.
    backlog = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    backlog.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    backlog.bind(("127.0.0.1", 0))
    backlog.listen(16)
    sp2 = backlog.getsockname()[1]
    client2 = socket.create_connection(("127.0.0.1", sp2), timeout=2)
    cp2 = client2.getsockname()[1]
    client2.sendall(b"hi")
    client2.close()
    time.sleep(harness.SETTLE_S)
    describe("in the listen backlog (accept not called)", sp2, cp2)
    backlog.close()
    harness._close(client2)


if __name__ == "__main__":
    main()
