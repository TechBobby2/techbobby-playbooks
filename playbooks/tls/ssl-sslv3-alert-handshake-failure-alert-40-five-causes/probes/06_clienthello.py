"""Capture the TLS 1.3 ClientHello each client sends and parse its key share.

Five runs per variant on loopback with a raw listening socket that reads the first TLS record
and closes. The Python default context is the same client the matrix used for the TLS 1.3
version cell; the OpenSSL client is varied by ``-groups`` to measure how much of the hello the
default post-quantum hybrid key share accounts for.

    python3 probes/06_clienthello.py      # writes results/06_clienthello.json
"""
from __future__ import annotations

import json
import pathlib
import socket
import ssl
import subprocess
import threading

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "06_clienthello.json"
RUNS = 5
GROUP_NAMES = {"11ec": "X25519MLKEM768", "001d": "X25519"}


def parse_clienthello(record: bytes) -> dict:
    if len(record) < 5 or record[0] != 22 or record[1:3] != b"\x03\x01":
        raise ValueError(f"not a TLS handshake record: {record[:8].hex()}")
    record_len = int.from_bytes(record[3:5], "big")
    handshake = record[5:5 + record_len]
    if handshake[0] != 1:
        raise ValueError("the record is not a ClientHello")
    handshake_len = int.from_bytes(handshake[1:4], "big")
    body = handshake[4:4 + handshake_len]
    i = 2 + 32
    i += 1 + body[i]
    cs_len = int.from_bytes(body[i:i + 2], "big")
    i += 2 + cs_len
    i += 1 + body[i]
    extensions_len = int.from_bytes(body[i:i + 2], "big")
    i += 2
    end = i + extensions_len
    extensions: dict[int, bytes] = {}
    while i < end:
        kind = int.from_bytes(body[i:i + 2], "big")
        size = int.from_bytes(body[i + 2:i + 4], "big")
        extensions[kind] = body[i + 4:i + 4 + size]
        i += 4 + size
    groups: list[str] = []
    if 10 in extensions:
        data = extensions[10]
        count = int.from_bytes(data[0:2], "big")
        groups = [data[2 + 2 * k:4 + 2 * k].hex() for k in range(count // 2)]
    shares: list[dict] = []
    if 51 in extensions:
        data = extensions[51]
        total = int.from_bytes(data[0:2], "big")
        j = 2
        while j < 2 + total:
            group = data[j:j + 2].hex()
            key_len = int.from_bytes(data[j + 2:j + 4], "big")
            shares.append({"group": group, "group_name": GROUP_NAMES.get(group, group),
                           "key_len": key_len})
            j += 4 + key_len
    versions: list[str] = []
    if 43 in extensions:
        data = extensions[43]
        versions = [data[1 + 2 * k:3 + 2 * k].hex() for k in range(data[0] // 2)]
    return {"record_len": len(record), "handshake_len": handshake_len,
            "extension_bytes": extensions_len, "chosen_version_offer": versions[-1:],
            "supported_groups": groups, "key_shares": shares}


def capture(client) -> bytes:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    box: dict[str, bytes] = {}

    def serve() -> None:
        conn, _ = server.accept()
        conn.settimeout(5.0)
        data = b""
        try:
            while len(data) < 5:
                chunk = conn.recv(5 - len(data))
                if not chunk:
                    break
                data += chunk
            if len(data) == 5:
                need = int.from_bytes(data[3:5], "big")
                while len(data) < 5 + need:
                    chunk = conn.recv(5 + need - len(data))
                    if not chunk:
                        break
                    data += chunk
        except OSError:
            pass
        box["record"] = data
        conn.close()
        server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        client(port)
    except (OSError, ssl.SSLError):
        pass
    thread.join(10)
    return box.get("record", b"")


def python_default(port: int) -> None:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        context.wrap_socket(sock, server_hostname="localhost")
    finally:
        sock.close()


def openssl_client(groups: str | None):
    def client(port: int) -> None:
        command = ["openssl", "s_client", "-connect", f"127.0.0.1:{port}", "-tls1_3", "-msg"]
        if groups:
            command += ["-groups", groups]
        subprocess.run(command, input=b"", capture_output=True, timeout=20, check=False)
    return client


VARIANTS = {
    "python_default": python_default,
    "openssl_default": openssl_client(None),
    "openssl_groups_X25519": openssl_client("X25519"),
    "openssl_groups_X25519MLKEM768": openssl_client("X25519MLKEM768"),
}


def main() -> None:
    output: dict = {"probe": "06_clienthello", "runs_per_variant": RUNS, "variants": {}}
    for name, client in VARIANTS.items():
        runs = [parse_clienthello(capture(client)) for _ in range(RUNS)]
        first = runs[0]
        consistent = all(run == first for run in runs)
        if not consistent:
            raise SystemExit(f"{name}: the ClientHello shape changed between runs: {runs}")
        output["variants"][name] = {"runs": RUNS, "summary": first, "consistent": consistent}
        print(name, first["record_len"], [(s["group_name"], s["key_len"])
                                            for s in first["key_shares"]])
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
