"""Loopback servers and TLS-client helpers shared by the WRONG_VERSION_NUMBER probes."""
from __future__ import annotations

import errno as errno_mod
import re
import socket
import ssl
import threading
import time

CODE_LINE = re.compile(r"_ssl\.c:(\d+)")
REASON_MSG = re.compile(r"^\[SSL: ([A-Z0-9_]+)\] (.*?) \(_ssl\.c:\d+\)$")


def printable(data: bytes) -> str:
    out = []
    for byte in data:
        out.append(chr(byte) if 32 <= byte < 127 else ".")
    return "".join(out)


def describe(exc: BaseException) -> dict:
    """What a log line carries for a failed handshake."""
    code = getattr(exc, "errno", None)
    reason = getattr(exc, "reason", None)
    library = getattr(exc, "library", None)
    if not isinstance(reason, str):
        reason = None
    if not isinstance(library, str):
        library = None
    text = " ".join(str(exc).split())
    match = CODE_LINE.search(text)
    parsed = REASON_MSG.match(text)
    return {
        "class": type(exc).__name__,
        "module": type(exc).__module__,
        "message": text[:200],
        "reason": reason,
        "library": library,
        "errno": code if isinstance(code, int) else None,
        "errno_name": errno_mod.errorcode.get(code) if isinstance(code, int) else None,
        "code_line": int(match.group(1)) if match else None,
        "outer_reason": reason,
        "reason_from_message": parsed.group(1) if parsed else None,
        "outcome": (reason or (type(exc).__name__ if parsed is None else parsed.group(1))),
    }


def outcome_of(record: dict) -> str:
    if record.get("reason"):
        return record["reason"]
    if record.get("reason_from_message"):
        return record["reason_from_message"]
    if record.get("ok"):
        return "ok"
    return record.get("class") or "unknown"


class Lab:
    """A one-shot loopback listener that greets one TLS client with a chosen payload."""

    def __init__(self, payload: bytes = b"", *, mode: str = "send", read_first: bool = True,
                 hold_s: float = 0.0, timeout: float = 0.6):
        self.payload = payload
        self.mode = mode
        self.read_first = read_first
        self.hold_s = hold_s
        self.timeout = timeout
        self.port = 0
        self.received = b""
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "Lab":
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(5.0)
        self._sock = server
        self.port = server.getsockname()[1]
        self._thread = threading.Thread(target=self._run, args=(server,), daemon=True)
        self._thread.start()
        return self

    def _run(self, server: socket.socket) -> None:
        try:
            conn, _ = server.accept()
        except OSError:
            server.close()
            return
        try:
            conn.settimeout(self.timeout)
            if self.read_first:
                try:
                    self.received = conn.recv(65536)
                except OSError:
                    pass
            if self.mode in ("send", "close"):
                if self.payload:
                    try:
                        conn.sendall(self.payload)
                    except OSError:
                        pass
            elif self.mode == "echo":
                try:
                    conn.sendall(self.received)
                except OSError:
                    pass
            elif self.mode == "hang":
                time.sleep(self.hold_s)
            if self.hold_s and self.mode != "hang":
                time.sleep(self.hold_s)
        finally:
            try:
                conn.close()
            except OSError:
                pass
            server.close()

    def join(self) -> None:
        if self._thread:
            self._thread.join(timeout=3.0)

    def __exit__(self, *exc_info) -> None:
        self.join()


def client_context(*, verify: bool = False, minimum=None, maximum=None) -> ssl.SSLContext:
    if verify:
        context = ssl.create_default_context()
    else:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    if minimum is not None:
        context.minimum_version = minimum
    if maximum is not None:
        context.maximum_version = maximum
    return context


def attempt(port: int, *, verify: bool = False, minimum=None, maximum=None,
            timeout: float = 0.25, server_hostname: str = "tls.test") -> dict:
    """Connect, wrap, and record what the handshake raised (or the negotiated version)."""
    context = client_context(verify=verify, minimum=minimum, maximum=maximum)
    started = time.perf_counter_ns()
    try:
        raw = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    except OSError as exc:
        return {"ok": False, **describe(exc), "connect_failed": True}
    raw.settimeout(timeout)
    try:
        tls = context.wrap_socket(raw, server_hostname=server_hostname)
    except BaseException as exc:                                # noqa: BLE001 - recorded
        elapsed = (time.perf_counter_ns() - started) / 1000.0
        try:
            raw.close()
        except OSError:
            pass
        return {"ok": False, **describe(exc), "elapsed_us": round(elapsed, 2)}
    elapsed = (time.perf_counter_ns() - started) / 1000.0
    record = {"ok": True, "class": None, "reason": None, "library": None, "errno": None,
              "errno_name": None, "message": "", "code_line": None,
              "version": tls.version(), "cipher": tls.cipher()[0] if tls.cipher() else None,
              "elapsed_us": round(elapsed, 2)}
    tls.close()
    return record
