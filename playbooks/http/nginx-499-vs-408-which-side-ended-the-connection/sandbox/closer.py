"""Which side ended an HTTP request, and what the access log says about it.

The decision table in ``ENDINGS`` is nginx's: every row is the pair of a phase in the request
lifecycle and the event the reading side observed, with the code nginx finalises the request
with and the error-log message the source produces for it. ``Edge`` is a small reverse proxy
that runs those rules over real sockets, so a probe can watch the client, the server and the
kernel at the same time.

One line in nginx stands between a row and the access log, and it is the one this module gets
wrong most easily: a code is written into the log only if no status was set yet *or* nothing of
the response has been written on the connection (``ngx_http_terminate_request`` and
``ngx_http_free_request`` both carry it). So a close during ``sending to client`` is finalised
as a 499, and the access line is still a 200: the status of the response that was already under
uway, with ``$body_bytes_sent`` stopped where the socket stopped. ``logged`` is that line.

Nothing here guesses at a vendor's behaviour beyond the rows below; where the source and the
reproduction can disagree, the table is what the tests hold still.
"""
from __future__ import annotations

import dataclasses
import re
import selectors
import socket
import threading
import time

WAIT = "waiting for request"
HEADER = "reading request line and headers"
BODY = "reading request body"
UPSTREAM = "processing request"
SEND = "sending to client"
KEEPALIVE = "keepalive"

PHASES = (WAIT, HEADER, BODY, UPSTREAM, SEND, KEEPALIVE)

# The status a response that is already being written keeps: this proxy only ever answers 200,
# and nginx keeps whatever its own response had.
KEPT = 200

EOF = "eof"
RESET = "reset"
TIMEOUT = "timeout"
ERROR = "error"

EVENTS = (EOF, RESET, TIMEOUT, ERROR)


@dataclasses.dataclass(frozen=True)
class Ending:
    """One row: what nginx finalises the request with, what it logs, and what that means."""
    phase: str
    event: str
    status: int | None          # the code imposed; None is a request that never existed
    message: str                # the error-log text, empty where nginx writes none
    label: str                  # the sentence a reader of the log needs
    keeps: bool = False         # True: a response already under way keeps its own status

    @property
    def logged(self) -> bool:
        return self.status is not None


# The rows the source settles. A client that closes before its first byte produces no request
# at all, which is why it produces no access-log line; the same is true of an idle keepalive
# connection. A close in the middle of the head or the body is a 400, not a 499: the request
# never became complete, so there was nothing for nginx to abandon. 408 is the timeout, and it
# is also what a client gets for reading too slowly once the response is under way.
ENDINGS: dict[tuple[str, str], Ending] = {
    (WAIT, EOF): Ending(WAIT, EOF, None,
                        "client closed connection",
                        "no request was read: nothing in the access log"),
    (WAIT, RESET): Ending(WAIT, RESET, None,
                          "",
                          "a reset before the first byte: nothing in the access log"),
    (WAIT, TIMEOUT): Ending(WAIT, TIMEOUT, None,
                            "client timed out",
                            "connected and sent nothing: nothing in the access log"),
    (HEADER, EOF): Ending(HEADER, EOF, 400,
                          "client prematurely closed connection",
                          "the request head was never finished: 400"),
    (HEADER, TIMEOUT): Ending(HEADER, TIMEOUT, 408,
                              "client timed out",
                              "the head did not arrive inside client_header_timeout: 408"),
    (BODY, EOF): Ending(BODY, EOF, 400,
                        "client prematurely closed connection",
                        "the body was never finished: 400"),
    (HEADER, RESET): Ending(HEADER, RESET, 400,
                            "",
                            "the connection was reset mid-head: 400, with no error line"),
    (BODY, TIMEOUT): Ending(BODY, TIMEOUT, 408,
                            "client timed out",
                            "the body stalled past client_body_timeout: 408"),
    (BODY, RESET): Ending(BODY, RESET, 400,
                          "",
                          "the connection was reset mid-body: 400, with no error line"),
    (UPSTREAM, TIMEOUT): Ending(UPSTREAM, TIMEOUT, 504,
                                "upstream timed out (110: Connection timed out) while "
                                "reading response header from upstream",
                                "the origin missed proxy_read_timeout: 504"),
    (UPSTREAM, ERROR): Ending(UPSTREAM, ERROR, 502,
                              "upstream prematurely closed connection",
                              "the origin dropped the connection: 502"),
    (UPSTREAM, EOF): Ending(UPSTREAM, EOF, 499,
                            "client prematurely closed connection, "
                            "so upstream connection is closed too",
                            "the request was complete and being worked on: 499"),
    (UPSTREAM, RESET): Ending(UPSTREAM, RESET, 499,
                              "client prematurely closed connection, "
                              "so upstream connection is closed too",
                              "the client reset a request that was being worked on: 499"),
    # The three rows below are the ones that need the second half of the rule: the code is what
    # nginx finalises with, but the response head has usually gone out already, so the access
    # line keeps the response's own status and only $body_bytes_sent shrinks.
    (SEND, EOF): Ending(SEND, EOF, 499,
                        "client prematurely closed connection",
                        "the client left while the response was being written: the status "
                        "stands, $body_bytes_sent stops there",
                        keeps=True),
    (SEND, RESET): Ending(SEND, RESET, 499,
                          "client prematurely closed connection",
                          "the client reset a response that was being written: the status "
                          "stands, the bytes stop",
                          keeps=True),
    (SEND, TIMEOUT): Ending(SEND, TIMEOUT, 408,
                            "client timed out (110: Connection timed out) while sending "
                            "to client",
                            "the client stopped reading past send_timeout: the status "
                            "stands, the bytes stop",
                            keeps=True),
    (KEEPALIVE, EOF): Ending(KEEPALIVE, EOF, None,
                             "client closed keepalive connection",
                             "the previous request already has its own line"),
    (KEEPALIVE, TIMEOUT): Ending(KEEPALIVE, TIMEOUT, None,
                                 "client timed out",
                                 "the previous request already has its own line"),
    (KEEPALIVE, RESET): Ending(KEEPALIVE, RESET, None,
                               "",
                               "the previous request already has its own line"),
    (WAIT, ERROR): Ending(WAIT, ERROR, None,
                          "",
                          "a read error before the first byte: nothing in the access log"),
    (HEADER, ERROR): Ending(HEADER, ERROR, 400,
                            "",
                            "a read error mid-head: 400, with no error line"),
    (BODY, ERROR): Ending(BODY, ERROR, 400,
                          "",
                          "a read error mid-body: 400, with no error line"),
}


def ending(phase: str, event: str) -> Ending:
    """The row for one phase and one event, refusing either name if it is not in the table."""
    if phase not in PHASES:
        raise KeyError(f"unknown phase {phase!r}")
    if event not in EVENTS:
        raise KeyError(f"unknown event {event!r}")
    try:
        return ENDINGS[(phase, event)]
    except KeyError:
        raise KeyError(f"no row for {event} in {phase}") from None


def status_for(phase: str, event: str) -> int | None:
    return ending(phase, event).status


# --------------------------------------------------------------------------- the line that decides
def imposed_status(imposed: int | None, status: int | None, sent: int) -> int | None:
    """nginx's own guard, from ``ngx_http_terminate_request`` and ``ngx_http_free_request``:

        if (rc > 0 && (mr->headers_out.status == 0 || mr->connection->sent == 0)) {
            mr->headers_out.status = rc;
        }

    A code an ending imposes reaches the access log only when no status was set yet or no byte
    of the response has been written on this connection. Once a response is under way its own
    status stands, and the line records how far the body got.
    """
    if imposed is None:
        return None
    if imposed > 0 and (not status or sent == 0):
        return imposed
    return status


def logged(row: Ending, sent: int = 0, status: int | None = None) -> int | None:
    """The code the access log holds when this row ends the request.

    ``sent`` is what the socket had already taken of the response and ``status`` is the status
    that response carried; for every row but the three at ``sending to client`` nothing has
    been written, so the imposed code is what the log shows.
    """
    return imposed_status(row.status, status if row.keeps else None, sent)


# --------------------------------------------------------------------------- reading a log
# The format is the one this page recommends: nginx's combined log plus the four fields that
# separate the two numbers below, $request_time and $upstream_response_time.
LOG_FORMAT = ('$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent '
              '"$http_referer" "$http_user_agent" rt=$request_time '
              'urt=$upstream_response_time')

ACCESS_RE = re.compile(
    r'^(?P<remote>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] "(?P<request>[^"]*)" '
    r'(?P<status>\d{3}|-) (?P<bytes>\d+|-) "(?P<referer>[^"]*)" "(?P<agent>[^"]*)"'
    r'(?: rt=(?P<request_time>[\d.]+|-))?(?: urt=(?P<upstream_time>[\d.]+|-))?')


@dataclasses.dataclass(frozen=True)
class AccessLine:
    remote: str
    request: str
    status: int | None
    bytes_sent: int
    request_time: float
    upstream_time: float | None

    @property
    def waited_on_upstream(self) -> bool:
        return self.upstream_time is not None and self.upstream_time > 0

    @property
    def upstream_gap(self) -> float:
        """The part of the request that was not upstream: reading the client, writing to it."""
        if self.upstream_time is None:
            return self.request_time
        return round(self.request_time - self.upstream_time, 3)


def parse_access(line: str) -> AccessLine:
    """One access-log line, in the format above, as the four numbers a verdict needs."""
    match = ACCESS_RE.match(line.strip())
    if not match:
        raise ValueError(f"not an access line in this format: {line.strip()[:120]!r}")
    fields = match.groupdict()
    return AccessLine(
        remote=fields["remote"],
        request=fields["request"],
        status=None if fields["status"] == "-" else int(fields["status"]),
        bytes_sent=0 if fields["bytes"] in (None, "-") else int(fields["bytes"]),
        request_time=0.0 if fields.get("request_time") in (None, "-")
        else float(fields["request_time"]),
        upstream_time=None if fields.get("upstream_time") in (None, "-")
        else float(fields["upstream_time"]),
    )


def verdict(line: AccessLine) -> str:
    """The sentence that turns a status code into the side that ended the request."""
    if line.status == 499:
        return "the client left while nginx was working on a complete request"
    if line.status == 408:
        if line.waited_on_upstream:
            return "the client stalled while nginx was holding the connection open"
        return "the client did not finish sending, or stopped reading, inside the timeout"
    if line.status == 400 and line.bytes_sent == 0:
        return "the client closed before the request was complete"
    if line.status == KEPT:
        return ("nothing was imposed: a complete answer, or one cut off mid-body, and "
                "$body_bytes_sent says which")
    return "no ending to attribute"


def advice(line: AccessLine) -> str:
    """The one change that removes this kind of ending, in the order it costs least."""
    if line.status == 499:
        if line.upstream_time is not None and line.upstream_time >= 1.0:
            return "shorten the wait before the first byte, or raise the client's timeout"
        return "find out which client gives up; a browser tab is not one of them"
    if line.status == 408:
        if line.waited_on_upstream:
            return "the response is too slow to read: check send_timeout and the body size"
        return "raise client_header_timeout or client_body_timeout for this route"
    if line.status == 400 and line.bytes_sent == 0:
        return "nothing to tune; the request never arrived complete"
    if line.status == KEPT:
        return "compare $body_bytes_sent with the size: a short one is a reader that left"
    return "keep the line, it is the control"


# --------------------------------------------------------------------------- the proxy
class Edge:
    """A reverse proxy that ends a request the way the table above says it ends.

    One connection per thread, one upstream socket per request. Every phase boundary, every
    read result and every timeout is recorded, because those are the facts the page counts.
    """

    def __init__(self, upstream: tuple[str, int] | None = None, *,
                 client_header_timeout: float = 1.0, client_body_timeout: float = 1.0,
                 keepalive_timeout: float = 2.0, send_timeout: float = 1.0,
                 proxy_read_timeout: float = 3.0, cacheable: bool = False,
                 body_bytes: int = 2000, send_buffer: int = 16_384,
                 keepalive: bool = True) -> None:
        self.upstream = upstream
        self.client_header_timeout = client_header_timeout
        self.client_body_timeout = client_body_timeout
        self.keepalive_timeout = keepalive_timeout
        self.send_timeout = send_timeout
        self.proxy_read_timeout = proxy_read_timeout
        self.cacheable = cacheable
        self.body_bytes = body_bytes
        self.send_buffer = send_buffer
        self.keepalive = keepalive
        self.host = "127.0.0.1"
        self.port = 0
        self.access: list[dict] = []
        self.error_log: list[dict] = []
        self.trace: list[dict] = []        # one entry per connection, with its phases
        self.stored: list[int] = []        # bodies a cacheable upstream finished after an abort
        self._lock = threading.Lock()
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> "Edge":
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((self.host, 0))
        server.listen(64)
        server.settimeout(0.2)
        self._server = server
        self.port = server.getsockname()[1]
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def __enter__(self) -> "Edge":
        return self.start()

    def __exit__(self, *exc_info) -> None:
        self.stop()

    def url(self, path: str = "/") -> str:
        return f"http://{self.host}:{self.port}{path}"

    def _accept(self) -> None:
        assert self._server is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    # -- one connection ----------------------------------------------------
    def _serve(self, conn: socket.socket) -> None:
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, self.send_buffer)
        started = time.monotonic()
        trace = {"started": started, "phases": [], "requests": 0}
        with self._lock:
            self.trace.append(trace)

        def note(phase: str, event: str, detail: str = "") -> Ending:
            row = ending(phase, event)
            elapsed = round((time.monotonic() - started) * 1000, 1)
            with self._lock:
                trace["phases"].append({"phase": phase, "event": event,
                                        "at_ms": elapsed, "detail": detail})
                if row.message:
                    self.error_log.append({"at_ms": elapsed, "phase": phase, "event": event,
                                           "message": row.message, "detail": detail})
            return row

        def record(status: int | None, request_time: float,
                   upstream_time: float | None, bytes_sent: int) -> None:
            with self._lock:
                self.access.append({"request": self._label(trace), "status": status,
                                    "request_time": round(request_time, 3),
                                    "upstream_time": None if upstream_time is None
                                    else round(upstream_time, 3),
                                    "bytes_sent": bytes_sent,
                                    "at_ms": round((time.monotonic() - started) * 1000, 1)})
                trace["requests"] += 1

        def finish(phase: str, event: str, upstream_time: float | None = None,
                   detail: str = "", sent: int = 0, response: int | None = None) -> Ending:
            """End the request here, log it the way nginx's own guard does, and answer if it can."""
            row = note(phase, event, detail)
            status = logged(row, sent, response)
            record(status, time.monotonic() - trace.get("request_started", started),
                   upstream_time, sent)
            if sent == 0 and status is not None and 400 <= status < 600 and status != 499:
                self._error_page(conn, status)
            return row

        phase = WAIT
        buffer = b""
        try:
            while True:
                if phase == WAIT:
                    conn.settimeout(self.client_header_timeout)
                    first = self._recv(conn, trace, WAIT)
                    if first is None:
                        note(WAIT, trace.get("last_event", EOF))
                        return
                    trace["first_byte_ms"] = round((time.monotonic() - started) * 1000, 1)
                    buffer = first
                    phase = HEADER
                    continue

                if phase == HEADER:
                    head = self._head_complete(buffer)
                    if head is None:
                        conn.settimeout(self.client_header_timeout)
                        data = self._recv(conn, trace, HEADER)
                        if data is None:
                            finish(HEADER, trace.get("last_event", EOF))
                            return
                        buffer += data
                        continue
                    request_line, headers, rest = head
                    trace["head"] = buffer[:len(buffer) - len(rest)]
                    buffer = rest
                    length = int(headers.get("content-length", "0") or 0)
                    trace["method"], trace["path"] = (request_line.split(" ") + ["/"])[:2]
                    trace["request_started"] = time.monotonic()
                    trace["body_needed"] = length
                    phase = BODY if length else UPSTREAM
                    continue

                if phase == BODY:
                    if len(buffer) >= trace["body_needed"]:
                        phase = UPSTREAM
                        continue
                    conn.settimeout(self.client_body_timeout)
                    data = self._recv(conn, trace, BODY)
                    if data is None:
                        finish(BODY, trace.get("last_event", EOF))
                        return
                    buffer += data
                    continue

                if phase == UPSTREAM:
                    outcome = self._proxy(conn, trace["head"] + buffer, note, trace)
                    if outcome is None:
                        note(UPSTREAM, trace.get("last_event", TIMEOUT))
                        record(504, time.monotonic() - trace["request_started"], None, 0)
                        self._error_page(conn, 504)
                        return
                    status, upstream_time, body, client_gone = outcome
                    if client_gone is not None:
                        finish(UPSTREAM, client_gone, upstream_time)
                        return
                    trace["upstream_time"] = upstream_time
                    trace["started_sending_at_ms"] = round(
                        (time.monotonic() - started) * 1000, 1)
                    trace["response"] = (
                        f"HTTP/1.1 {status} OK\r\nContent-Length: {len(body)}\r\n"
                        f"Connection: {'keep-alive' if self.keepalive else 'close'}\r\n\r\n"
                    ).encode() + body
                    phase = SEND
                    continue

                if phase == SEND:
                    kind, sent = self._send(conn, trace["response"])
                    if kind == "sent":
                        record(200, time.monotonic() - trace["request_started"],
                               trace["upstream_time"], sent)
                        if not self.keepalive:
                            return
                        phase = KEEPALIVE
                        buffer = b""
                        continue
                    if kind == TIMEOUT:
                        trace["sent_before_timeout"] = sent
                    finish(SEND, TIMEOUT if kind == TIMEOUT else (EOF if kind == EOF else RESET),
                           trace["upstream_time"], detail=f"{sent} bytes written",
                           sent=sent, response=KEPT)
                    return

                if phase == KEEPALIVE:
                    conn.settimeout(self.keepalive_timeout)
                    data = self._recv(conn, trace, KEEPALIVE)
                    if data is None:
                        note(KEEPALIVE, trace.get("last_event", EOF))
                        return
                    buffer = data
                    phase = HEADER
                    continue
        finally:
            try:
                conn.close()
            except OSError:
                pass

    # -- phases ------------------------------------------------------------
    def _recv(self, conn: socket.socket, trace: dict, phase: str) -> bytes | None:
        """One read, with this phase's timeout, and the event it produced left on the trace."""
        try:
            data = conn.recv(65536)
        except (socket.timeout, TimeoutError):
            trace["last_event"] = TIMEOUT
            return None
        except ConnectionResetError:
            trace["last_event"] = RESET
            return None
        except OSError:
            trace["last_event"] = ERROR
            return None
        if not data:
            trace["last_event"] = EOF
            return None
        trace["last_event"] = None
        trace["phases"].append({"phase": phase, "event": "read",
                                "at_ms": round((time.monotonic() - trace["started"]) * 1000, 1),
                                "detail": f"{len(data)} bytes"})
        return data

    @staticmethod
    def _head_complete(buffer: bytes):
        end = buffer.find(b"\r\n\r\n")
        if end < 0:
            return None
        head = buffer[:end].decode("latin-1")
        lines = head.split("\r\n")
        request_line = lines[0]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                name, _, value = line.partition(":")
                headers[name.strip().lower()] = value.strip()
        return request_line, headers, buffer[end + 4:]

    def _error_page(self, conn: socket.socket, status: int) -> None:
        body = (f"<html><head><title>{status}</title></head><body><center>"
                f"<h1>{status}</h1></center></body></html>\n").encode()
        head = (f"HTTP/1.1 {status} Error\r\nContent-Type: text/html\r\n"
                f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n").encode()
        try:
            conn.settimeout(self.send_timeout)
            conn.sendall(head + body)
        except OSError:
            pass

    def _proxy(self, conn: socket.socket, buffer: bytes, note, trace: dict):
        """Send the request upstream and wait, watching the client socket the whole time."""
        if self.upstream is None:
            return 200, 0.0, b"x" * self.body_bytes, None
        started = time.monotonic()
        up = socket.create_connection(self.upstream, timeout=self.proxy_read_timeout)
        up.settimeout(None)
        selector = selectors.DefaultSelector()
        client_gone = None
        try:
            up.sendall(buffer)
            selector.register(up, selectors.EVENT_READ, "upstream")
            selector.register(conn, selectors.EVENT_READ, "client")
            received = b""
            while True:
                events = selector.select(self.proxy_read_timeout)
                if not events:
                    trace["last_event"] = TIMEOUT
                    return None
                for key, _ in events:
                    if key.data == "client":
                        try:
                            data = conn.recv(65536)
                        except ConnectionResetError:
                            event = RESET
                        except BlockingIOError:
                            continue
                        else:
                            event = EOF if not data else None
                        if event in (EOF, RESET):
                            if client_gone is None:
                                client_gone = event
                                trace["client_event_at_ms"] = round(
                                    (time.monotonic() - started) * 1000, 1)
                            if not self.cacheable:
                                up.close()
                                trace["upstream_closed_with_client"] = True
                                return None, round(time.monotonic() - started, 3), b"", event
                            trace["upstream_kept"] = True
                            selector.unregister(conn)
                            continue
                    else:
                        chunk = up.recv(65536)
                        if not chunk:
                            status, body = _split_response(received)
                            elapsed = round(time.monotonic() - started, 3)
                            if trace.get("upstream_kept"):
                                with self._lock:
                                    self.stored.append(len(body))
                            return status, elapsed, body, client_gone
                        received += chunk
        finally:
            try:
                up.close()
            except OSError:
                pass
            selector.close()

    def _send(self, conn: socket.socket, payload: bytes) -> tuple[str, int]:
        view = memoryview(payload)
        sent = 0
        conn.settimeout(self.send_timeout)
        while sent < len(payload):
            try:
                sent += conn.send(view[sent:min(len(payload), sent + 32_768)])
            except (socket.timeout, TimeoutError):
                return TIMEOUT, sent
            except ConnectionResetError:
                return RESET, sent
            except BrokenPipeError:
                return EOF, sent
            except OSError:
                return RESET, sent
        return "sent", sent

    @staticmethod
    def _label(trace: dict) -> str:
        return f"{trace.get('method', '?')} {trace.get('path', '/')}"


def _split_response(raw: bytes) -> tuple[int, bytes]:
    head, _, body = raw.partition(b"\r\n\r\n")
    first = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    parts = first.split(" ")
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    return status, body
