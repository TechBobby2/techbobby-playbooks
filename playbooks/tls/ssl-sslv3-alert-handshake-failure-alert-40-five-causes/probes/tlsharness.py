"""A threaded TLS server, a client and a recording TCP tap between them.

Every cell in 02_matrix.py runs this same harness: one listener, one tap on an
ephemeral port, one client attempt. The tap concatenates the bytes each direction
carried, so the TLS records (type, length, first bytes of the body) can be read back
after the attempt has ended.
"""
from __future__ import annotations

import json
import pathlib
import socket
import ssl
import struct
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
CERTS = ROOT / "certs"
RESULTS = ROOT / "results"

CONTENT_TYPES = {20: "change_cipher_spec", 21: "alert", 22: "handshake", 23: "application_data"}


def write_result(name: str, record: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / name).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")


def parse_records(blob: bytes) -> list[dict]:
    """Walk TLS records in a byte stream; stop when the next record is incomplete."""
    out: list[dict] = []
    index = 0
    while index + 5 <= len(blob):
        kind = blob[index]
        version = blob[index + 1:index + 3].hex()
        length = struct.unpack("!H", blob[index + 3:index + 5])[0]
        if index + 5 + length > len(blob):
            break
        body = blob[index + 5:index + 5 + length]
        out.append({"type": kind, "type_name": CONTENT_TYPES.get(kind, "other"),
                    "version": version, "length": length, "body_prefix": body[:4].hex(),
                    "body_len": len(body), "raw_len": 5 + length})
        index += 5 + length
    return out


class Tap:
    """A one-shot TCP relay that records the bytes in both directions."""

    def __init__(self) -> None:
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.to_server = bytearray()
        self.to_client = bytearray()
        self._threads: list[threading.Thread] = []
        self._ready = threading.Event()

    def serve(self, upstream_port: int) -> None:
        def run() -> None:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            self._ready.set()
            try:
                upstream = socket.create_connection(("127.0.0.1", upstream_port), timeout=5)
            except OSError:
                client.close()
                return

            def pump(source: socket.socket, sink: socket.socket, store: bytearray) -> None:
                source.settimeout(4)
                try:
                    while True:
                        chunk = source.recv(65536)
                        if not chunk:
                            break
                        store += chunk
                        sink.sendall(chunk)
                except OSError:
                    pass
                try:
                    sink.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

            t1 = threading.Thread(target=pump, args=(client, upstream, self.to_server))
            t2 = threading.Thread(target=pump, args=(upstream, client, self.to_client))
            t1.start()
            t2.start()
            for thread in (t1, t2):
                thread.join(timeout=4)
            for sock in (client, upstream):
                try:
                    sock.close()
                except OSError:
                    pass

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self._threads.append(thread)

    def close(self) -> None:
        try:
            self.listener.close()
        except OSError:
            pass


def server_ctx(*, min_version=None, max_version=None, ciphers: str | None = None,
               verify: bool = False, sni_alert: int | None = None,
               alpn: list[str] | None = None) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERTS / "server.pem", CERTS / "server.key")
    if min_version is not None:
        ctx.minimum_version = min_version
    if max_version is not None:
        ctx.maximum_version = max_version
    if ciphers:
        ctx.set_ciphers(ciphers)
    if verify:
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(CERTS / "ca.pem")
    if sni_alert is not None:
        code = sni_alert

        def callback(_sslsocket, _name, _context):
            return code

        ctx.sni_callback = callback
    if alpn:
        ctx.set_alpn_protocols(alpn)
    return ctx


def client_ctx(*, min_version=None, max_version=None, ciphers: str | None = None,
               client_cert: bool = False, cert_other_ca: bool = False,
               alpn: list[str] | None = None, check_hostname: bool = True,
               verify: bool = True) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if verify:
        ctx.load_verify_locations(CERTS / "ca.pem")
    else:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    ctx.check_hostname = check_hostname and verify
    if min_version is not None:
        ctx.minimum_version = min_version
    if max_version is not None:
        ctx.maximum_version = max_version
    if ciphers:
        ctx.set_ciphers(ciphers)
    if client_cert:
        ctx.load_cert_chain(CERTS / "client.pem", CERTS / "client.key")
    if cert_other_ca:
        ctx.load_cert_chain(CERTS / "otherclient.pem", CERTS / "otherclient.key")
    if alpn:
        ctx.set_alpn_protocols(alpn)
    return ctx


def describe_exception(exc: BaseException) -> dict:
    return {
        "class": type(exc).__name__,
        "reason": getattr(exc, "reason", None),
        "library": getattr(exc, "library", None),
        "message": str(exc),
        "errno": getattr(exc, "errno", None),
        "verify_code": getattr(exc, "verify_code", None),
        "verify_message": getattr(exc, "verify_message", None),
    }


def run_tls(*, server: ssl.SSLContext, client: ssl.SSLContext,
            server_hostname: str = "localhost") -> dict:
    """One TLS attempt through the tap. Returns both ends' exceptions and the records."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    server_port = listener.getsockname()[1]
    tap = Tap()
    tap.serve(server_port)
    result: dict = {}

    def server_side() -> None:
        try:
            conn, _ = listener.accept()
            conn.settimeout(5)
            with server.wrap_socket(conn, server_side=True) as tls:
                result["server_handshake"] = "ok"
                result["server_version"] = tls.version()
                result["server_alpn"] = tls.selected_alpn_protocol()
                try:
                    result["server_echo"] = tls.recv(64).decode("latin-1")
                except Exception as exc:                    # noqa: BLE001 - recorded
                    result["server_after"] = describe_exception(exc)
        except Exception as exc:                            # noqa: BLE001 - recorded
            result["server_exc"] = describe_exception(exc)
        finally:
            try:
                listener.close()
            except OSError:
                pass

    thread = threading.Thread(target=server_side, daemon=True)
    thread.start()

    started = time.perf_counter()
    raw = socket.create_connection(("127.0.0.1", tap.port), timeout=5)
    try:
        with client.wrap_socket(raw, server_hostname=server_hostname) as tls:
            result["client_handshake"] = "ok"
            result["client_version"] = tls.version()
            result["client_alpn"] = tls.selected_alpn_protocol()
            try:
                tls.sendall(b"ping")
                result["client_recv"] = tls.recv(64).decode("latin-1")
            except Exception as exc:                        # noqa: BLE001 - recorded
                result["client_after"] = describe_exception(exc)
    except Exception as exc:                                # noqa: BLE001 - recorded
        result["client_exc"] = describe_exception(exc)
    result["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)

    thread.join(timeout=6)
    time.sleep(0.15)
    tap.close()

    to_server = bytes(tap.to_server)
    to_client = bytes(tap.to_client)
    result["tap"] = {
        "client_to_server": parse_records(to_server),
        "server_to_client": parse_records(to_client),
        "client_to_server_bytes": len(to_server),
        "server_to_client_bytes": len(to_client),
        "server_to_client_tail_hex": to_client[-32:].hex(),
    }
    alert = alert_record_of(result["tap"]["server_to_client"])
    if alert is not None:
        result["tap"]["alert"] = alert
    client_alert = alert_record_of(result["tap"]["client_to_server"])
    if client_alert is not None:
        result["tap"]["client_alert"] = client_alert
    return result


def alert_record_of(records: list[dict]) -> dict | None:
    """The plaintext Alert record (type 21) a server sent, if there was one."""
    for record in reversed(records):
        if record["type"] == 21 and record["length"] == 2:
            body = bytes.fromhex(record["body_prefix"])
            return {"level": body[0], "description": body[1],
                    "level_name": {1: "warning", 2: "fatal"}.get(body[0], "unknown"),
                    "record_length": record["raw_len"],
                    "hex": "15" + record["version"] + f"{record['length']:04x}" + record["body_prefix"]}
    return None
