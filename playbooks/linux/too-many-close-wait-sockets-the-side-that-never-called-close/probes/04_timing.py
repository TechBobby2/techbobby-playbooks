"""Time the state changes after a client close(): 6 numbers, 7 runs each.

    python3 probes/04_timing.py     # writes results/04_timing.json

    cw_state_ms        client close() -> the server socket's TCP_INFO state byte is 8
                       (CLOSE_WAIT); polled with getsockopt, no file reads
    recv_eof_ms        client close() -> a thread blocked in recv() returns b''
    finwait2_reader_ms client close() -> client row reads FIN_WAIT2 in /proc/net/tcp while a
                       server thread is blocked in recv() (client sent 2 bytes)
    finwait2_unread_ms the same, with the 2 bytes left unread and nothing reading the socket
    finwait2_fin_only_ms the same, client closed without sending any data
    asyncio_close_ms   client close() -> asyncio default transport closed (server row gone)
    http_close_ms      client close() -> http.server handler closed the socket (server row gone)

The last five poll /proc/net/tcp, and one scan of that file takes as long as `scan_ms`
(measured first): a value near the scan time means the change was in place at the first
read that could see it. The three FIN_WAIT2 rows measure a contrast between two shapes
(two bytes and a FIN against a FIN alone) and not the kernel's delayed-ACK timer: the
timer itself is not isolated here, and a polled value is good only to about one scan.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import socket
import statistics
import sys
import threading
import time
from http.server import ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402
import harness  # noqa: E402

OUT = ROOT / "results" / "04_timing.json"
RUNS = 7
POLL_S = 0.0002
LIMIT_S = 1.0
TCP_INFO = socket.TCP_INFO
CLOSE_WAIT_STATE_BYTE = 8


def scan_ms(samples: int = 12) -> float:
    times = []
    for _ in range(samples):
        started = time.perf_counter()
        cw.parse_proc_net_tcp()
        times.append((time.perf_counter() - started) * 1000)
    return round(statistics.median(times), 2)


def states(sp: int, cp: int) -> tuple[str, str]:
    rows = cw.parse_proc_net_tcp()
    server, client = cw.find_pair(rows, sp, cp)
    return (server[0].state if server else "none",
            client[0].state if client else "none")


def wait_state(sp: int, cp: int, side: int, wanted: str, since: float) -> float:
    while time.perf_counter() - since < LIMIT_S:
        pair = states(sp, cp)
        if pair[side] == wanted:
            return (time.perf_counter() - since) * 1000
        time.sleep(POLL_S)
    raise TimeoutError(f"{side} never reached {wanted}: {states(sp, cp)}")


def measure_pair(mode: str) -> dict:
    """mode 'reader': send + block in recv; 'unread': send, nobody reads; 'fin_only': close."""
    listener, sp, client, conn, cp = harness._open()
    result: dict = {}
    if mode == "reader":
        eof: dict = {}
        blocking = threading.Event()

        def read_loop() -> None:
            blocking.set()
            while conn.recv(16):
                pass
            eof["at"] = time.perf_counter()

        thread = threading.Thread(target=read_loop, daemon=True)
        thread.start()
        blocking.wait(1)
        time.sleep(0.03)
        client.sendall(b"hi")
        time.sleep(0.02)
        since = time.perf_counter()
        client.close()
        while conn.getsockopt(socket.IPPROTO_TCP, TCP_INFO, 512)[0] != CLOSE_WAIT_STATE_BYTE:
            if time.perf_counter() - since > LIMIT_S:
                raise TimeoutError("TCP_INFO never showed CLOSE_WAIT")
        result["cw_state_ms"] = round((time.perf_counter() - since) * 1000, 3)
        thread.join(1)
        result["recv_eof_ms"] = round((eof["at"] - since) * 1000, 3)
        result["finwait2_reader_ms"] = round(
            wait_state(sp, cp, 1, "FIN_WAIT2", since), 2)
    elif mode == "unread":
        client.sendall(b"hi")
        time.sleep(0.02)
        since = time.perf_counter()
        client.close()
        result["finwait2_unread_ms"] = round(
            wait_state(sp, cp, 1, "FIN_WAIT2", since), 2)
    else:
        since = time.perf_counter()
        client.close()
        result["finwait2_fin_only_ms"] = round(
            wait_state(sp, cp, 1, "FIN_WAIT2", since), 2)
    harness._close(conn, listener)
    return result


def measure_asyncio() -> float:
    loop = asyncio.new_event_loop()
    holder: dict = {}
    ready = threading.Event()

    class Protocol(asyncio.Protocol):
        def connection_made(self, transport) -> None:
            holder["transport"] = transport

        def data_received(self, data: bytes) -> None:
            pass

    def run() -> None:
        asyncio.set_event_loop(loop)
        holder["server"] = loop.run_until_complete(
            loop.create_server(Protocol, "127.0.0.1", 0))
        ready.set()
        loop.run_forever()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    ready.wait(2)
    sp = holder["server"].sockets[0].getsockname()[1]
    client = socket.create_connection(("127.0.0.1", sp), timeout=2)
    client.settimeout(2)
    cp = client.getsockname()[1]
    client.sendall(b"hi")
    time.sleep(0.05)
    since = time.perf_counter()
    client.close()
    ms = wait_state(sp, cp, 0, "none", since)
    loop.call_soon_threadsafe(holder["server"].close)

    def stop() -> None:
        for task in asyncio.all_tasks(loop):
            task.cancel()
        loop.stop()

    loop.call_soon_threadsafe(stop)
    thread.join(1)
    loop.close()
    harness._close(client)
    return round(ms, 2)


def measure_http() -> float:
    server = ThreadingHTTPServer(("127.0.0.1", 0), harness._Ok)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sp = server.server_address[1]
    client = socket.create_connection(("127.0.0.1", sp), timeout=2)
    client.settimeout(2)
    cp = client.getsockname()[1]
    harness._http_get(client)
    time.sleep(0.02)
    since = time.perf_counter()
    client.close()
    ms = wait_state(sp, cp, 0, "none", since)
    server.shutdown()
    server.server_close()
    return round(ms, 2)


def summary(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 3),
            "min": min(values), "max": max(values), "values": values}


def main() -> None:
    scan = scan_ms()
    samples: dict[str, list[float]] = {
        "cw_state_ms": [], "recv_eof_ms": [], "finwait2_reader_ms": [],
        "finwait2_unread_ms": [], "finwait2_fin_only_ms": [],
        "asyncio_close_ms": [], "http_close_ms": [],
    }
    for _ in range(RUNS):
        reader = measure_pair("reader")
        for key in ("cw_state_ms", "recv_eof_ms", "finwait2_reader_ms"):
            samples[key].append(reader[key])
        samples["finwait2_unread_ms"].append(
            measure_pair("unread")["finwait2_unread_ms"])
        samples["finwait2_fin_only_ms"].append(
            measure_pair("fin_only")["finwait2_fin_only_ms"])
        samples["asyncio_close_ms"].append(measure_asyncio())
        samples["http_close_ms"].append(measure_http())
        print({key: samples[key][-1] for key in samples})
    record = {"meta": {"runs": RUNS, "poll_ms": round(POLL_S * 1000, 1),
                       "scan_ms": scan, "limit_ms": int(LIMIT_S * 1000)},
              "measurements": {key: summary(values) for key, values in samples.items()}}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("scan_ms", scan)
    for key, row in record["measurements"].items():
        print(f"{key:18} median {row['median']:8.3f}  min {row['min']:8.3f}  max {row['max']:8.3f}")


if __name__ == "__main__":
    main()
