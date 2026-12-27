"""After the first record: a later record whose version disagrees sends alert 70.

Five loopback cells, five runs each:
  client_after_first_0200      a 0303 handshake record, then a 0200 record: the client writes alert 70,
                               OpenSSL's queue holds WRONG_VERSION_NUMBER at tlsany_meth.c:81 first and
                               record layer failure at rec_layer_s3.c:698 last, so CPython raises
                               [SSL] record layer failure (_ssl.c:1011) with reason None.
  client_after_first_0303      control: the same first record and a valid 0303 second record: EOF.
  server_after_negotiation_0301  TLS 1.2 server; after its ServerHello flight a 0301 record arrives:
                               the same record layer failure and alert 70.
  server_alert_0301            TLS 1.2 server; a 0301 alert record: [SSL: WRONG_VERSION_NUMBER]
                               with reason set and no alert sent (SSL_AD_NO_ALERT branch).
  openssl_s_client_after_first openssl s_client against the 0200 sequence, 5 runs: rc 1, read 14
                               bytes (9 of record 1 plus the 5-byte header of record 2), two error
                               lines.

    python3 probes/14_after_first.py    # writes results/14_after_first.json
"""
from __future__ import annotations

import json
import re
import socket
import ssl
import subprocess
import threading
import time

from common import ROOT, save
from lab import client_context, describe

SANDBOX = ROOT / "sandbox"
CERT = SANDBOX / "cert.pem"
KEY = SANDBOX / "key.pem"
RUNS_EACH = 5
CLIENT_TIMEOUT = 0.25

# 16 03 03 00 04: handshake record, record version 0x0303, four bytes of a handshake message
# (ServerHello, length 16) that is left unfinished so the client reads the next record.
FIRST_RECORD = bytes.fromhex("16 03 03 00 04" + "02000010")
SECOND_0200 = bytes.fromhex("16 02 00 00 05") + b"hello"
SECOND_0303 = bytes.fromhex("16 03 03 00 05") + b"hello"
ALERT_0301 = bytes.fromhex("15 03 01 00 02" + "0228")

ALERT_NAMES = {40: "handshake_failure", 70: "protocol_version"}


def first5(data: bytes) -> str:
    return " ".join(f"{byte:02x}" for byte in data[:5])


def alert_of(data: bytes) -> dict:
    """The first alert record the peer wrote back, if any."""
    if len(data) >= 7 and data[0] == 0x15:
        return {"bytes": data[:7].hex(" "), "version": data[1:3].hex(),
                "level": data[5], "description": data[6],
                "description_name": ALERT_NAMES.get(data[6], "other")}
    return {"bytes": data[:7].hex(" ") if data else "", "version": None,
            "level": None, "description": None, "description_name": None}


def client_cell(payload: bytes, *, hold: float = 0.12) -> dict:
    """A loopback listener sends the payload after the ClientHello and records what comes back."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(5.0)
    port = server.getsockname()[1]
    seen: dict = {}

    def serve() -> None:
        conn, _ = server.accept()
        try:
            conn.settimeout(0.5)
            seen["client_hello_bytes"] = len(conn.recv(65536))
            conn.sendall(payload)
            conn.settimeout(hold)
            after = b""
            try:
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    after += chunk
            except OSError:
                pass
            seen["after"] = after
        finally:
            try:
                conn.close()
            except OSError:
                pass
            server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    context = client_context()
    started = time.perf_counter_ns()
    raw = socket.create_connection(("127.0.0.1", port), timeout=CLIENT_TIMEOUT)
    raw.settimeout(CLIENT_TIMEOUT)
    try:
        tls = context.wrap_socket(raw, server_hostname="tls.test")
        record = {"ok": True, "class": None, "reason": None, "library": None, "errno": None,
                  "errno_name": None, "message": "", "code_line": None, "version": tls.version()}
        tls.close()
    except BaseException as exc:                                  # noqa: BLE001 - recorded
        record = {"ok": False, **describe(exc)}
        try:
            raw.close()
        except OSError:
            pass
    elapsed = round((time.perf_counter_ns() - started) / 1000.0, 2)
    thread.join(timeout=3.0)
    after = seen.get("after", b"")
    record.update({
        "elapsed_us": elapsed,
        "client_hello_bytes": seen.get("client_hello_bytes"),
        "payload_first5": first5(payload),
        "payload_bytes": len(payload),
        "after_hex": after.hex(" "),
        "after_bytes": len(after),
        **{f"alert_{key}": value for key, value in alert_of(after).items()},
    })
    return record


def tls12_client_hello() -> bytes:
    """A real TLS 1.2 ClientHello, built by CPython's own client without a socket."""
    context = client_context(maximum=ssl.TLSVersion.TLSv1_2)
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = context.wrap_bio(incoming, outgoing, server_hostname="localhost")
    try:
        tls.do_handshake()
    except ssl.SSLWantReadError:
        pass
    return outgoing.read()



def server_cell(second_record: bytes, *, hold: float = 0.3) -> dict:
    """A Python TLS 1.2 server: ClientHello in, ServerHello flight out, then the chosen record."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(CERT), str(KEY))
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(5.0)
    port = server.getsockname()[1]
    box: dict = {}

    def serve() -> None:
        conn, _ = server.accept()
        conn.settimeout(2.0)
        try:
            tls = context.wrap_socket(conn, server_side=True)
            box["server"] = {"ok": True, "version": tls.version()}
        except BaseException as exc:                              # noqa: BLE001 - recorded
            box["server"] = {"ok": False, **describe(exc)}
        finally:
            try:
                conn.close()
            except OSError:
                pass
            server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    hello = tls12_client_hello()
    client = socket.create_connection(("127.0.0.1", port), timeout=3.0)
    client.sendall(hello)
    client.settimeout(hold)
    flight = b""
    try:
        while True:
            chunk = client.recv(65536)
            if not chunk:
                break
            flight += chunk
    except (socket.timeout, OSError):
        pass
    started = time.perf_counter_ns()
    client.sendall(second_record)
    client.settimeout(1.0)
    after = b""
    try:
        while True:
            chunk = client.recv(65536)
            if not chunk:
                break
            after += chunk
    except (socket.timeout, OSError):
        pass
    elapsed = round((time.perf_counter_ns() - started) / 1000.0, 2)
    try:
        client.close()
    except OSError:
        pass
    thread.join(timeout=3.0)
    return {
        "server": box.get("server") or {"ok": False, "class": "NoResult"},
        "client_hello_bytes": len(hello),
        "client_hello_first5": first5(hello),
        "flight_bytes": len(flight),
        "flight_first5": first5(flight),
        "second_record_first5": first5(second_record),
        "second_record_bytes": len(second_record),
        "after_hex": after.hex(" "),
        "after_bytes": len(after),
        **{f"alert_{key}": value for key, value in alert_of(after).items()},
        "elapsed_us": elapsed,
    }


ERROR_LINE = re.compile(r"error:([0-9A-F]{8}):SSL routines:(?::?)([^:]*):([^:]*):([^:]+):(\d+):")


def s_client_cell(payload: bytes) -> dict:
    """openssl s_client against the same sequence: its error queue is printed in full."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(5.0)
    port = server.getsockname()[1]
    box: dict = {}

    def serve() -> None:
        conn, _ = server.accept()
        try:
            conn.settimeout(0.5)
            box["client_hello_bytes"] = len(conn.recv(65536))
            conn.sendall(payload)
            conn.settimeout(0.2)
            try:
                conn.recv(65536)
            except OSError:
                pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
            server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    done = subprocess.run(["openssl", "s_client", "-connect", f"127.0.0.1:{port}",
                           "-servername", "tls.test"], input="", capture_output=True, text=True,
                          timeout=30)
    thread.join(timeout=3.0)
    output = done.stdout + done.stderr
    read = re.search(r"SSL handshake has read (\d+) bytes", output)
    errors = [{"code": match.group(1), "function": match.group(2), "reason": match.group(3),
               "file": match.group(4), "line": int(match.group(5))}
              for match in ERROR_LINE.finditer(output)]
    flat: dict = {"error_count": len(errors)}
    for index, error in enumerate(errors, start=1):
        for key, value in error.items():
            flat[f"error{index}_{key}"] = value
    return {
        "exit_code": done.returncode,
        "handshake_read_bytes": int(read.group(1)) if read else None,
        **flat,
        "errors": errors,
        "error_lines": [line.strip()[line.find("error:"):] for line in output.splitlines()
                        if "error:" in line],
    }


def signature(record: dict) -> str:
    keep = {key: value for key, value in record.items()
            if key not in ("elapsed_us", "client_hello_bytes")}
    return json.dumps(keep, sort_keys=True)


CELLS = [
    ("client_after_first_0200",
     "client reads a 0303 handshake record then a 0200 record",
     lambda: client_cell(FIRST_RECORD + SECOND_0200)),
    ("client_after_first_0303",
     "control: the same first record then a valid 0303 record",
     lambda: client_cell(FIRST_RECORD + SECOND_0303)),
    ("server_after_negotiation_0301",
     "TLS 1.2 server; after its ServerHello flight a 0301 handshake record arrives",
     lambda: server_cell(bytes.fromhex("16 03 01 00 05") + b"hello")),
    ("server_alert_0301",
     "TLS 1.2 server; a 0301 alert record arrives after its ServerHello flight",
     lambda: server_cell(ALERT_0301)),
    ("openssl_s_client_after_first",
     "openssl s_client against the 0303 then 0200 sequence",
     lambda: s_client_cell(FIRST_RECORD + SECOND_0200)),
]


def main() -> None:
    cells: dict[str, dict] = {}
    all_identical = True
    for name, label, run in CELLS:
        runs = [run() for _ in range(RUNS_EACH)]
        first = runs[0]
        marker = signature(first)
        identical = sum(1 for record in runs if signature(record) == marker)
        if identical != RUNS_EACH:
            all_identical = False
        cells[name] = {"label": label, "runs": RUNS_EACH, "identical_runs": identical, **first}
        outcome = (first.get("reason") or first.get("class") or
                   (first.get("server") or {}).get("reason") or
                   (first.get("server") or {}).get("class") or
                   (first.get("errors") or [{}])[0].get("reason") or "ok")
        print(f"{name:32s} {str(outcome):32s} {identical}/{RUNS_EACH} "
              f"alert={first.get('alert_bytes', '')!r}")
    meta = {"cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
            "all_identical": all_identical, "client_timeout_s": CLIENT_TIMEOUT,
            "first_record_hex": FIRST_RECORD.hex(" "),
            "second_record_0200_hex": SECOND_0200.hex(" "),
            "second_record_0303_hex": SECOND_0303.hex(" "),
            "alert_0301_hex": ALERT_0301.hex(" ")}
    save("14_after_first.json", {"meta": meta, "cells": cells})
    print(json.dumps({key: meta[key] for key in ("cells", "calls", "all_identical")}, indent=1))


if __name__ == "__main__":
    main()
