"""The tests for the ending table and for the proxy that runs it."""
from __future__ import annotations

import pathlib
import socket
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

import closer
from closer import (BODY, EOF, ENDINGS, HEADER, KEEPALIVE, PHASES, RESET, SEND, TIMEOUT,
                    UPSTREAM, WAIT, AccessLine, Edge, advice, ending, parse_access, verdict)

GOOD_LINE = ('203.0.113.9 - - [15/Dec/2026:11:02:41 +0900] "GET /pricing HTTP/1.1" 200 5120 '
             '"-" "Mozilla/5.0" rt=0.912 urt=0.901')


def test_every_phase_and_event_pair_that_matters_is_in_the_table() -> None:
    for phase in (WAIT, HEADER, BODY, UPSTREAM, SEND):
        for event in (EOF, RESET, TIMEOUT):
            assert (phase, event) in ENDINGS, (phase, event)


def test_a_client_that_leaves_before_its_first_byte_has_no_status() -> None:
    assert ENDINGS[(WAIT, EOF)].status is None
    assert ENDINGS[(WAIT, TIMEOUT)].status is None


def test_a_close_mid_head_is_a_400_and_not_a_499() -> None:
    assert ENDINGS[(HEADER, EOF)].status == 400
    assert ENDINGS[(HEADER, RESET)].status == 400
    assert ENDINGS[(BODY, EOF)].status == 400
    assert ENDINGS[(BODY, RESET)].status == 400


def test_a_timeout_mid_head_or_body_is_408() -> None:
    assert ENDINGS[(HEADER, TIMEOUT)].status == 408
    assert ENDINGS[(BODY, TIMEOUT)].status == 408


def test_only_a_complete_request_being_worked_on_produces_499() -> None:
    for phase in (UPSTREAM, SEND):
        for event in (EOF, RESET):
            assert ENDINGS[(phase, event)].status == 499
            assert "prematurely closed" in ENDINGS[(phase, event)].message


def test_an_upstream_wait_that_runs_out_is_504_not_408() -> None:
    assert ENDINGS[(UPSTREAM, TIMEOUT)].status == 504


def test_a_reader_that_stalls_gets_408() -> None:
    assert ENDINGS[(SEND, TIMEOUT)].status == 408


def test_only_the_sending_rows_keep_the_status_the_response_had() -> None:
    keeping = {row.phase for row in ENDINGS.values() if row.keeps}
    assert keeping == {SEND}
    assert all(row.keeps for (phase, _), row in ENDINGS.items() if phase == SEND)


def test_a_close_mid_response_leaves_the_200_and_a_short_byte_count() -> None:
    row = ending(SEND, EOF)
    assert row.status == 499
    assert closer.logged(row, sent=8192, status=200) == 200
    assert closer.logged(row, sent=0, status=200) == 499


def test_a_send_timeout_mid_response_also_leaves_the_200() -> None:
    row = ending(SEND, TIMEOUT)
    assert closer.logged(row, sent=4096, status=200) == 200
    assert closer.logged(row, sent=0, status=200) == 408
    assert "while sending to client" in row.message


def test_a_status_already_set_stands_even_with_nothing_written() -> None:
    assert closer.imposed_status(499, None, 0) == 499
    assert closer.imposed_status(499, 200, 1) == 200
    assert closer.imposed_status(None, 200, 0) is None
    assert closer.imposed_status(408, 0, 0) == 408


def test_a_keepalive_close_has_no_line_of_its_own() -> None:
    assert ENDINGS[(KEEPALIVE, EOF)].status is None
    assert ENDINGS[(KEEPALIVE, TIMEOUT)].status is None


def test_the_upstream_message_says_the_upstream_went_with_the_client() -> None:
    assert "upstream connection is closed too" in ENDINGS[(UPSTREAM, EOF)].message


def test_ending_refuses_a_name_that_is_not_in_the_table() -> None:
    with pytest.raises(KeyError):
        ending("reading a carrier pigeon", EOF)
    with pytest.raises(KeyError):
        ending(HEADER, "hangup")


def test_status_for_reads_the_table() -> None:
    assert closer.status_for(UPSTREAM, EOF) == 499
    assert closer.status_for(WAIT, EOF) is None


def test_the_phases_are_the_lifecycle_in_order() -> None:
    assert PHASES[0] == WAIT and PHASES[-1] == KEEPALIVE
    assert len(PHASES) == 6


# ------------------------------------------------------------------ reading a log
def test_a_combined_line_with_the_two_times_is_parsed() -> None:
    line = parse_access(GOOD_LINE)
    assert line.status == 200
    assert line.bytes_sent == 5120
    assert line.request_time == 0.912
    assert line.upstream_time == 0.901


def test_a_line_without_the_extra_fields_still_parses() -> None:
    line = parse_access('203.0.113.9 - - [15/Dec/2026:11:02:41 +0900] "GET / HTTP/1.1" 499 0 '
                        '"-" "curl/8.5.0"')
    assert line.status == 499
    assert line.request_time == 0.0
    assert line.upstream_time is None


def test_a_dash_status_is_no_status() -> None:
    line = parse_access('203.0.113.9 - - [15/Dec/2026:11:02:41 +0900] "GET / HTTP/1.1" - 0 '
                        '"-" "-" rt=- urt=-')
    assert line.status is None


def test_an_upstream_time_is_subtracted_from_the_request_time() -> None:
    line = AccessLine(remote="x", request="GET /", status=499, bytes_sent=0,
                      request_time=1.2, upstream_time=1.0)
    assert line.upstream_gap == pytest.approx(0.2)
    assert line.waited_on_upstream is True


def test_a_line_that_is_not_an_access_line_is_refused() -> None:
    with pytest.raises(ValueError):
        parse_access("2026/12/15 11:02:41 [error] 31#31: client timed out")


def test_the_verdict_names_the_side_that_left() -> None:
    sentences = {
        499: "the client left while nginx was working on a complete request",
        408: "the client did not finish sending, or stopped reading, inside the timeout",
        400: "the client closed before the request was complete",
    }
    for status, expected in sentences.items():
        line = AccessLine(remote="x", request="GET /", status=status, bytes_sent=0,
                          request_time=0.4, upstream_time=None)
        assert verdict(line) == expected


def test_advice_for_a_499_points_at_the_wait() -> None:
    line = AccessLine(remote="x", request="GET /", status=499, bytes_sent=0,
                      request_time=2.5, upstream_time=2.4)
    assert "shorten the wait" in advice(line)


def test_advice_for_a_408_after_an_upstream_wait_points_at_reading_speed() -> None:
    line = AccessLine(remote="x", request="GET /", status=408, bytes_sent=17_000,
                      request_time=3.0, upstream_time=1.0)
    assert "too slow to read" in advice(line)


def test_advice_for_a_400_says_there_is_nothing_to_tune() -> None:
    line = AccessLine(remote="x", request="GET /", status=400, bytes_sent=0,
                      request_time=0.1, upstream_time=None)
    assert "nothing to tune" in advice(line)


# ------------------------------------------------------------------ the proxy itself
@pytest.fixture()
def edge() -> Edge:
    server = Edge(client_header_timeout=0.3, client_body_timeout=0.3, keepalive_timeout=0.3,
                  send_timeout=0.3, proxy_read_timeout=1.0).start()
    yield server
    server.stop()


def connect(server: Edge) -> socket.socket:
    return socket.create_connection(("127.0.0.1", server.port), timeout=3)


def test_a_complete_request_is_a_200(edge: Edge) -> None:
    sock = connect(edge)
    sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
    raw = b""
    sock.settimeout(3)
    while b"HTTP/1.1" not in raw or len(raw) < 40:
        chunk = sock.recv(65536)
        if not chunk:
            break
        raw += chunk
    sock.close()
    assert edge.access[0]["status"] == 200
    assert raw.startswith(b"HTTP/1.1 200")


def test_a_half_written_head_is_logged_400(edge: Edge) -> None:
    sock = connect(edge)
    sock.sendall(b"GET / HT")
    sock.close()
    for _ in range(30):
        if edge.access:
            break
        import time
        time.sleep(0.02)
    assert edge.access[0]["status"] == 400
    assert "prematurely closed" in edge.error_log[0]["message"]


def test_a_head_that_stalls_is_logged_408_and_answered(edge: Edge) -> None:
    sock = connect(edge)
    sock.sendall(b"GET / HT")
    sock.settimeout(2)
    raw = sock.recv(65536)
    sock.close()
    assert edge.access[0]["status"] == 408
    assert raw.startswith(b"HTTP/1.1 408")


def test_a_client_that_never_writes_leaves_no_line(edge: Edge) -> None:
    sock = connect(edge)
    sock.settimeout(2)
    assert sock.recv(65536) == b""
    sock.close()
    assert edge.access == []
    assert edge.error_log[0]["message"] == "client timed out"


def test_a_close_before_the_first_byte_leaves_no_line(edge: Edge) -> None:
    sock = connect(edge)
    sock.close()
    for _ in range(30):
        if edge.error_log:
            break
        import time
        time.sleep(0.02)
    assert edge.access == []
    assert edge.error_log[0]["message"] == "client closed connection"


def test_a_client_that_closes_mid_body_is_logged_400(edge: Edge) -> None:
    sock = connect(edge)
    sock.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 10\r\n\r\n012")
    sock.close()
    for _ in range(30):
        if edge.access:
            break
        import time
        time.sleep(0.02)
    assert edge.access[0]["status"] == 400


def waiting_access(server: Edge, seconds: float = 3.0) -> list:
    import time
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if server.access:
            return list(server.access)
        time.sleep(0.02)
    return list(server.access)


def test_a_client_that_leaves_mid_response_keeps_its_200() -> None:
    server = Edge(body_bytes=4_000_000, send_buffer=4096).start()
    try:
        sock = connect(server)
        sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        import time
        time.sleep(0.2)
        sock.close()
        lines = waiting_access(server)
    finally:
        server.stop()
    assert lines and lines[0]["status"] == 200
    assert 0 < lines[0]["bytes_sent"] < 4_000_000


def test_a_reader_that_stops_reading_keeps_its_200_and_names_the_phase() -> None:
    server = Edge(send_timeout=0.3, body_bytes=8_000_000, send_buffer=4096).start()
    try:
        sock = connect(server)
        sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        lines = waiting_access(server, 4.0)
        messages = [row["message"] for row in server.error_log]
    finally:
        server.stop()
    assert lines and lines[0]["status"] == 200
    assert 0 < lines[0]["bytes_sent"] < 8_000_000
    assert any("while sending to client" in message for message in messages)
