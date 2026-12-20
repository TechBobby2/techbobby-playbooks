"""Harness for the curl exit-code measurements.

Every cell starts its own loopback server (or a closed port), runs the installed curl
against it, and records the exit code, the first stderr line, its duration and the number
of connections the server accepted. Nothing is shared between runs.
"""
from __future__ import annotations

import os
import pathlib
import re
import socket
import ssl
import struct
import subprocess
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
CERTS = HERE / "certs"
CERT = CERTS / "cert.pem"
KEY = CERTS / "key.pem"
BUNDLE = CERTS / "cert-and-key.pem"
CURL = "curl"


def ensure_cert() -> None:
    CERTS.mkdir(exist_ok=True)
    if not (CERT.exists() and KEY.exists() and BUNDLE.exists()):
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
             "-keyout", str(KEY), "-out", str(CERT), "-days", "30",
             "-subj", "/CN=localhost",
             "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
            check=True, capture_output=True)
        BUNDLE.write_bytes(CERT.read_bytes() + KEY.read_bytes())


def read_request(conn) -> bytes:
    conn.settimeout(2)
    data = b""
    while b"\r\n\r\n" not in data:
        try:
            chunk = conn.recv(65536)
        except OSError:
            break
        if not chunk:
            break
        data += chunk
    return data


def send_rst(conn) -> None:
    conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    conn.close()


def ok_reply(conn) -> None:
    read_request(conn)
    body = b"hello world"
    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body)
                 + body)
    conn.close()


def behavior(name: str, ctx: dict):
    """Return the server-side function for a named ending."""

    def function(conn):
        if name == "ok":
            ok_reply(conn)
        elif name == "read_then_close":
            read_request(conn)
            conn.close()
        elif name == "half_close_wr":
            conn.shutdown(socket.SHUT_WR)
            read_request(conn)
            conn.close()
        elif name == "partial_status_fin":
            read_request(conn)
            conn.sendall(b"HTTP/1.1")
            conn.close()
        elif name == "status_line_only_fin":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\n")
            conn.close()
        elif name == "cl100_no_body_fin":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n")
            conn.close()
        elif name == "cl100_half_fin":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n" + b"x" * 10)
            conn.close()
        elif name == "cl5_noterm_fin":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n")
            conn.close()
        elif name == "chunked_trunc_fin":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n")
            conn.close()
        elif name == "http10_eof_body":
            read_request(conn)
            conn.sendall(b"HTTP/1.0 200 OK\r\n\r\nhello world")
            conn.close()
        elif name == "close_on_accept":
            conn.close()
        elif name == "rst_on_accept":
            send_rst(conn)
        elif name == "read_then_rst":
            read_request(conn)
            send_rst(conn)
        elif name == "cl100_half_rst":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n" + b"x" * 10)
            send_rst(conn)
        elif name == "chunked_trunc_rst":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n")
            send_rst(conn)
        elif name == "garbage":
            read_request(conn)
            conn.sendall(b"not http at all\r\n\r\n")
            conn.close()
        elif name == "stall":
            read_request(conn)
            time.sleep(2.0)
            conn.close()
        elif name == "status_404":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 9\r\n\r\nnot found")
            conn.close()
        elif name == "http_text_on_accept":
            conn.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
            conn.close()
        elif name == "ssh_banner_on_accept":
            conn.sendall(b"SSH-2.0-OpenSSH_9.6p1\r\n")
            conn.close()
        elif name == "hello_then_close":
            conn.settimeout(2)
            try:
                conn.recv(4096)
            except OSError:
                pass
            conn.close()
        elif name == "hello_then_rst":
            conn.settimeout(2)
            try:
                conn.recv(4096)
            except OSError:
                pass
            send_rst(conn)
        elif name == "tls_ok":
            read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            conn.close()
        else:
            raise ValueError(f"unknown behavior {name}")

    return function


def tls_context(kind: str):
    ensure_cert()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERT, KEY)
    if kind == "tls12":
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    elif kind == "tls13":
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    elif kind == "cipher_tls12":
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.set_ciphers("ECDHE-RSA-AES128-SHA256")
    elif kind == "require_client":
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(CERT)
    elif kind == "require_client_tls12":
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(CERT)
    elif kind != "default":
        raise ValueError(f"unknown tls kind {kind}")
    return ctx


class Server(threading.Thread):
    """Accepts on 127.0.0.1:0 and hands each connection to `handler`."""

    def __init__(self, handler, tls_ctx=None, backlog: int = 16):
        super().__init__(daemon=True)
        self.handler = handler
        self.tls_ctx = tls_ctx
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(backlog)
        self.listener.settimeout(0.2)
        self.port = self.listener.getsockname()[1]
        self.lock = threading.Lock()
        self.accepted = 0
        self.accept_times: list[float] = []
        self.server_errors: list[str] = []
        self._stop_flag = False

    def run(self):
        while not self._stop_flag:
            try:
                conn, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self.lock:
                self.accepted += 1
                self.accept_times.append(time.perf_counter())
            threading.Thread(target=self.serve, args=(conn,), daemon=True).start()

    def serve(self, conn):
        try:
            if self.tls_ctx is not None:
                try:
                    conn = self.tls_ctx.wrap_socket(conn, server_side=True)
                except (ssl.SSLError, OSError) as exc:
                    with self.lock:
                        self.server_errors.append(f"{type(exc).__name__}: {exc}")
                    try:
                        conn.close()
                    except OSError:
                        pass
                    return
            self.handler(conn)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def close(self):
        self._stop_flag = True
        try:
            self.listener.close()
        except OSError:
            pass
        self.join(timeout=0.5)


class SequenceServer(Server):
    """First connection takes `first` (a failure behavior), later ones answer 200 OK."""

    def __init__(self, first: str | None, tls_ctx=None):
        super().__init__(None, tls_ctx=tls_ctx)
        self.first = first

    def serve(self, conn):
        with self.lock:
            index = self.accepted
        try:
            if self.tls_ctx is not None and index == 1 and self.first == "hello_then_close":
                conn.settimeout(2)
                try:
                    conn.recv(4096)
                except OSError:
                    pass
                conn.close()
                return
            if self.tls_ctx is not None:
                try:
                    conn = self.tls_ctx.wrap_socket(conn, server_side=True)
                except (ssl.SSLError, OSError) as exc:
                    with self.lock:
                        self.server_errors.append(f"{type(exc).__name__}: {exc}")
                    conn.close()
                    return
            if self.first == "always_close":
                behavior("read_then_close", {})(conn)
            elif index == 1:
                behavior(self.first, {})(conn)
            else:
                behavior("ok", {})(conn)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


def closed_port() -> int:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


class FullQueue:
    """A listener whose accept queue is full and never drained: new SYNs are dropped."""

    def __init__(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(0)
        self.port = self.listener.getsockname()[1]
        self.fillers: list[socket.socket] = []
        for _ in range(4):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setblocking(False)
            try:
                sock.connect(("127.0.0.1", self.port))
            except (BlockingIOError, OSError):
                pass
            self.fillers.append(sock)
            time.sleep(0.03)

    def close(self):
        for sock in self.fillers:
            try:
                sock.close()
            except OSError:
                pass
        try:
            self.listener.close()
        except OSError:
            pass


def normalize(message: str, port: int | None = None, extra: dict | None = None) -> str:
    text = message
    if port is not None:
        text = text.replace(f"port {port}", "port {port}")
    text = text.replace(str(HERE), "{here}")
    text = re.sub(r"after \d+ milliseconds with \d+ bytes received",
                  "after {ms} milliseconds with {bytes} bytes received", text)
    text = re.sub(r"after \d+ milliseconds", "after {ms} milliseconds", text)
    text = re.sub(r"after \d+ ms\b", "after {ms} ms", text)
    for key, value in (extra or {}).items():
        text = text.replace(str(value), "{" + key + "}")
    return text


def run_curl(args: list[str], timeout: float = 20.0) -> dict:
    started = time.perf_counter()
    done = subprocess.run([CURL] + args, capture_output=True, timeout=timeout)
    duration = (time.perf_counter() - started) * 1000
    stderr = done.stderr.decode("utf-8", "replace")
    lines = [line for line in stderr.splitlines() if line.strip()]
    first = lines[0] if lines else ""
    match = re.match(r"^curl: \((\d+)\) (.*)$", first)
    message = match.group(2) if match else first
    return {"exit": done.returncode, "duration_ms": round(duration, 1),
            "stderr_first": first, "message": message, "stderr_lines": len(lines),
            "stderr_all": stderr.strip("\n"),
            "stdout": done.stdout.decode("utf-8", "replace").strip()[:120]}


def run_cell(spec: dict, runs: int) -> dict:
    """Run one cell `runs` times; each run gets its own server or closed port."""
    kind = spec.get("kind", "server")
    extra_args = list(spec.get("args", []))
    records = []
    for _ in range(runs):
        server = None
        fillers: list[socket.socket] = []
        port = None
        try:
            if kind == "server":
                tls_ctx = tls_context(spec["tls"]) if spec.get("tls") else None
                server = Server(behavior(spec["behavior"], {}), tls_ctx=tls_ctx)
                server.start()
                port = server.port
                url = f"{spec.get('scheme', 'https' if tls_ctx else 'http')}://127.0.0.1:{port}/"
                args = ["-sS", "-o", "/dev/null"] + extra_args + [url]
            elif kind == "sequence":
                tls_ctx = tls_context(spec["tls"]) if spec.get("tls") else None
                server = SequenceServer(spec["first"], tls_ctx=tls_ctx)
                server.start()
                port = server.port
                url = f"{spec.get('scheme', 'https' if tls_ctx else 'http')}://127.0.0.1:{port}/"
                args = ["-sS", "-o", "/dev/null"] + extra_args + [url]
            elif kind == "closed":
                port = closed_port()
                url = f"http://127.0.0.1:{port}/"
                args = ["-sS", "-o", "/dev/null"] + extra_args + [url]
            elif kind == "proxy_closed":
                port = closed_port()
                url = "http://example.com/"
                args = ["-sS", "-o", "/dev/null"] + extra_args + [
                    "-x", f"http://127.0.0.1:{port}", url]
            elif kind == "unix_missing":
                path = f"/tmp/curlguard-missing-{os.getpid()}.sock"
                url = "http://localhost/"
                args = ["-sS", "-o", "/dev/null"] + extra_args + [
                    "--unix-socket", path, url]
            elif kind == "dns":
                url = "http://no-such-host.invalid/"
                args = ["-sS", "-o", "/dev/null"] + extra_args + [url]
            elif kind == "backlog_full":
                queue = FullQueue()
                fillers.append(queue)          # closed in the finally block
                port = queue.port
                url = f"http://127.0.0.1:{port}/"
                args = ["-sS", "-o", "/dev/null"] + extra_args + [url]
            else:
                raise ValueError(f"unknown kind {kind}")
            result = run_curl(args, timeout=spec.get("timeout", 20.0))
            result["stderr_text"] = result.pop("stderr_all", "")
            if server is not None:
                time.sleep(0.05)
                result["conns"] = server.accepted
                if server.accept_times and server.accepted > 1:
                    times = server.accept_times
                    result["conn_gaps_ms"] = [round((times[i + 1] - times[i]) * 1000)
                                              for i in range(len(times) - 1)]
                if server.server_errors:
                    result["server_errors"] = sorted(set(server.server_errors))
            result["message_norm"] = normalize(result["message"], port)
            result["stderr_text"] = "\n".join(
                normalize(line, port) for line in result["stderr_text"].splitlines())
            records.append(result)
        finally:
            for sock in fillers:
                sock.close()
            if server is not None:
                server.close()
    exits = {}
    messages = {}
    for record in records:
        exits[str(record["exit"])] = exits.get(str(record["exit"]), 0) + 1
        messages[record["message_norm"]] = messages.get(record["message_norm"], 0) + 1
    durations = sorted(record["duration_ms"] for record in records)
    summary = {
        "exit": records[0]["exit"],
        "exits": exits,
        "stable": len(exits) == 1 and max(messages.values()) == len(records),
        "message": max(messages, key=messages.get),
        "message_counts": messages,
        "duration_ms": {"min": durations[0], "median": durations[len(durations) // 2],
                        "max": durations[-1]},
        "stderr_lines": records[0]["stderr_lines"],
        "stdout": records[0]["stdout"],
    }
    if "conns" in records[0]:
        conns = sorted(record["conns"] for record in records)
        summary["conns"] = {"min": conns[0], "median": conns[len(conns) // 2], "max": conns[-1]}
    if "conn_gaps_ms" in records[0]:
        summary["conn_gaps_ms"] = records[0]["conn_gaps_ms"]
    if "server_errors" in records[0]:
        summary["server_errors"] = records[0]["server_errors"]
    return {"group": spec["group"], "args": extra_args, "runs": records, "summary": summary}
