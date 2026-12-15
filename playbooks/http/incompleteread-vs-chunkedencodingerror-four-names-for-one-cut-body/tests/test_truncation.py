"""The verdict module against the classes the four stacks really raise."""
from __future__ import annotations

import asyncio
import http.client
import pathlib
import sys

import aiohttp
import httpx
import pytest
import requests
import urllib3

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

import truncation  # noqa: E402
from truncserver import Origin  # noqa: E402


def raised(call):
    try:
        call()
    except BaseException as exc:  # noqa: BLE001
        return exc
    raise AssertionError("the ending raised nothing")


@pytest.fixture(scope="module")
def origin():
    with Origin() as server:
        yield server


def http_read(base: str, ending: str = "cl_short_fin"):
    connection = http.client.HTTPConnection("127.0.0.1", int(base.rsplit(":", 1)[1]), timeout=2.0)
    connection.request("GET", f"/s/{ending}")
    connection.getresponse().read()


def http_read_fin(base: str):
    http_read(base, "cl_short_fin")


def http_read_bad_size(base: str):
    http_read(base, "chunk_bad_size")


def http_read_missing_terminator(base: str):
    http_read(base, "chunk_no_last_fin")


def http_read_mid_chunk(base: str):
    http_read(base, "chunk_mid_fin")


def httpx_bad(base: str):
    with httpx.Client(timeout=2.0) as client:
        client.get(f"{base}/s/chunk_bad_size")


def httpx_mid_chunk(base: str):
    with httpx.Client(timeout=2.0) as client:
        with client.stream("GET", f"{base}/s/chunk_mid_fin") as response:
            for _piece in response.iter_raw():
                pass


def requests_fin(base: str):
    requests.get(f"{base}/s/cl_short_fin", timeout=2.0)


def requests_rst(base: str):
    requests.get(f"{base}/s/cl_short_rst", timeout=2.0)


def httpx_fin(base: str):
    with httpx.Client(timeout=2.0) as client:
        client.get(f"{base}/s/cl_short_fin")


def httpx_rst(base: str):
    with httpx.Client(timeout=2.0) as client:
        client.get(f"{base}/s/cl_short_rst")


def httpx_stall(base: str):
    with httpx.Client(timeout=1.0) as client:
        client.get(f"{base}/s/cl_stall")


def requests_stall(base: str):
    requests.get(f"{base}/s/cl_stall", timeout=1.0)


def aiohttp_bad(base: str):
    async def run():
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{base}/s/chunk_bad_size") as response:
                await response.read()
    asyncio.run(run())


def aiohttp_fin(base: str):
    async def run():
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{base}/s/cl_short_fin") as response:
                await response.read()
    asyncio.run(run())


def requests_chunk_terminator(base: str):
    requests.get(f"{base}/s/chunk_no_last_fin", timeout=2.0)


def test_http_client_short_body_carries_its_partial(origin):
    reading = truncation.classify(raised(lambda: http_read_fin(origin.base)))
    assert reading.kind == truncation.SHORT
    assert reading.partial == 400
    assert reading.retry == "safe"


def test_requests_names_a_length_cut_as_a_chunked_error(origin):
    exc = raised(lambda: requests_fin(origin.base))
    reading = truncation.classify(exc)
    assert type(exc).__name__ == "ChunkedEncodingError"
    assert reading.kind == truncation.SHORT
    assert reading.partial == 400
    assert "IncompleteRead" in reading.classes


def test_requests_reports_a_reset_inside_the_same_class(origin):
    reading = truncation.classify(raised(lambda: requests_rst(origin.base)))
    assert reading.kind == truncation.RESET
    assert "ConnectionResetError" in reading.classes


def test_httpx_remote_protocol_error_is_a_short_body(origin):
    reading = truncation.classify(raised(lambda: httpx_fin(origin.base)))
    assert reading.kind == truncation.SHORT
    assert reading.classes[0] == "RemoteProtocolError"
    assert reading.partial == 400


def test_httpx_reset_is_a_read_error(origin):
    reading = truncation.classify(raised(lambda: httpx_rst(origin.base)))
    assert reading.kind == truncation.RESET
    assert reading.classes[0] == "ReadError"


def test_a_stall_is_not_a_truncation(origin):
    for call in (httpx_stall, requests_stall):
        reading = truncation.classify(raised(lambda call=call: call(origin.base)))
        assert reading.kind == truncation.STALLED


def test_a_requests_stall_is_named_from_the_timeout_under_the_connection_error():
    """requests raises ConnectionError for a body that stalls, with the timeout chained below.

    This is the shape it really produces (the matrix records the same three classes), and it is
    why the module looks for the timeout family across the whole chain before it looks for a
    reset: the outer name of a stall reads like a connection error.
    """
    timeout = urllib3.exceptions.ReadTimeoutError(None, "http://example.invalid/body",
                                                  "Read timed out.")
    try:
        raise timeout
    except urllib3.exceptions.ReadTimeoutError as inner:
        try:
            raise requests.exceptions.ConnectionError(inner)
        except requests.exceptions.ConnectionError as outer:
            reading = truncation.classify(outer)
            assert type(outer).__name__ == "ConnectionError"
    assert reading.kind == truncation.STALLED
    assert reading.classes == ("ConnectionError", "ReadTimeoutError")
    # The same conclusion when only the outer name and the message survive to a log line, because
    # a reset is looked for after the timeout and not before it.
    assert truncation.kind_from(
        {"ConnectionError"},
        "HTTPConnectionPool(host='127.0.0.1', port=42813): Read timed out.") == truncation.STALLED
    # A reset that arrives under the same outer class is still a reset.
    assert truncation.kind_from(
        {"ConnectionError", "ConnectionResetError"},
        "('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))") \
        == truncation.RESET


def test_aiohttp_payload_error_is_a_short_body(origin):
    reading = truncation.classify(raised(lambda: aiohttp_fin(origin.base)))
    assert reading.kind == truncation.SHORT
    assert reading.partial == 400


def test_aiohttp_reports_bad_framing_as_a_response_error(origin):
    reading = truncation.classify(raised(lambda: aiohttp_bad(origin.base)))
    assert reading.kind == truncation.FRAMING
    assert reading.retry == "no"


def test_a_missing_terminator_is_a_short_body(origin):
    reading = truncation.classify(raised(lambda: requests_chunk_terminator(origin.base)))
    assert reading.kind == truncation.SHORT


def test_requests_names_a_broken_chunk_frame_by_a_class_in_the_chain(origin):
    framing = truncation.classify(raised(lambda: requests.get(
        f"{origin.base}/s/chunk_bad_size", timeout=2.0)))
    assert framing.kind == truncation.FRAMING
    assert "InvalidChunkLength" in framing.classes      # a class, not a wording


def test_aiohttp_names_a_broken_chunk_frame_by_a_class_in_the_chain(origin):
    framing = truncation.classify(raised(lambda: aiohttp_bad(origin.base)))
    assert framing.kind == truncation.FRAMING
    assert "BadHttpMessage" in framing.classes


def test_httpx_has_only_a_message_to_go_on(origin):
    framing = truncation.classify(raised(lambda: httpx_bad(origin.base)))
    assert framing.kind == truncation.FRAMING
    assert set(framing.classes) == {"RemoteProtocolError"}   # no class carries the framing


def test_the_stdlib_leaves_an_empty_chunked_failure_ambiguous(origin):
    bad = raised(lambda: http_read_bad_size(origin.base))
    empty = truncation.classify(bad)
    # No body byte was committed before the parse failed, so nothing on the exception counts one.
    assert type(bad).__name__ == "IncompleteRead"
    assert truncation.partial_count(bad) == (0, "attribute")
    assert empty.kind == truncation.AMBIGUOUS
    assert empty.retry == "no"
    assert "raise the same exception" in empty.notes[-1]


def test_the_stdlib_counts_the_bytes_a_missing_terminator_kept(origin):
    missing = raised(lambda: http_read_missing_terminator(origin.base))
    # The same class as a bad chunk-size line, with different evidence: two chunks arrived first,
    # so .partial holds their bytes and the class names a cut stream rather than an ambiguity.
    assert type(missing).__name__ == "IncompleteRead"
    assert truncation.partial_count(missing) == (300, "attribute")
    assert truncation.classify(missing).kind == truncation.SHORT


def test_the_stdlib_names_a_length_cut_with_its_expected_count(origin):
    exc = raised(lambda: http_read_fin(origin.base))
    assert getattr(exc, "expected", None) is not None    # the count, not the message, decides
    assert truncation.classify(exc).kind == truncation.SHORT


def test_the_findings_record_is_classified_by_the_same_rule():
    import json
    root = HERE.parent / "results"
    matrix = json.loads((root / "02_matrix.json").read_text(encoding="utf-8"))
    findings = json.loads((root / "07_findings.json").read_text(encoding="utf-8"))
    for key, cell in findings["cells"].items():
        row = matrix["rows"][f"{cell['ending']}|{cell['client']}"]
        first = row["runs"][0]
        if first["outcome"] != "raised":
            assert cell["kind"] is None
            continue
        classes, partials, expected = [], [], None
        for run in row["runs"]:
            for item in run["chain"]:
                classes.append(item["class"])
                if item["partial"] is not None:
                    partials.append(item["partial"])
                if isinstance(item.get("expected"), int) and expected is None:
                    expected = item["expected"]
        text = " ".join(item["message"] or "" for run in row["runs"] for item in run["chain"])
        assert truncation.kind_from(sorted(set(classes)), text, partials=partials,
                                    expected=expected) == cell["kind"], key


class IncompleteRead(Exception):
    """The shape of the stdlib class, for the policy tests: 400 of 1000 bytes by default."""

    def __init__(self, partial: bytes = b"x" * 400, expected: int | None = 600) -> None:
        super().__init__(f"IncompleteRead({len(partial)} bytes read, {expected} more expected)")
        self.partial = partial
        self.expected = expected


def test_post_is_not_retried_without_a_key():
    exc = IncompleteRead()
    reading = truncation.classify(exc, method="POST")
    assert reading.kind == truncation.SHORT
    assert reading.retry == "no"
    assert truncation.classify(exc, method="POST", idempotency_key=True).retry == "with_key"


def test_get_is_retried():
    assert truncation.classify(IncompleteRead(), method="GET").retry == "safe"


def test_put_is_idempotent_and_patch_is_not():
    assert truncation.classify(IncompleteRead(), method="PUT").retry == "safe"
    assert truncation.classify(IncompleteRead(), method="PATCH").retry == "no"


def test_an_ambiguous_stdlib_ending_is_not_retried_for_any_method():
    exc = IncompleteRead(partial=b"", expected=None)
    for method in ("GET", "DELETE", "POST"):
        reading = truncation.classify(exc, method=method, idempotency_key=True)
        assert reading.kind == truncation.AMBIGUOUS
        assert reading.retry == "no"


def test_framing_is_never_retried_even_for_get():
    exc = ValueError("illegal chunk header")
    reading = truncation.classify(exc, method="GET")
    assert reading.kind == truncation.FRAMING
    assert reading.retry == "no"


def test_partial_bytes_reads_the_message_when_there_is_no_attribute():
    class Fake(Exception):
        pass

    exc = Fake("peer closed connection without sending complete message body "
               "(received 412 bytes, expected 1000)")
    assert truncation.partial_bytes(exc) == 412
    assert truncation.partial_count(exc) == (412, "message")


def test_partial_count_reads_an_int_attribute_as_a_count():
    """urllib3 keeps ``.partial`` as an int where the stdlib keeps the bytes."""

    class IncompleteRead(Exception):
        def __init__(self) -> None:
            super().__init__("IncompleteRead(400 bytes read, 600 more expected)")
            self.partial = 400
            self.expected = 600

    assert truncation.partial_count(IncompleteRead()) == (400, "attribute")


def test_partial_count_says_when_the_count_is_one_level_down(origin):
    """The stdlib re-raises over the exception that holds the count; the README table says so."""
    count, where = truncation.partial_count(raised(lambda: http_read_mid_chunk(origin.base)))
    assert count == 200
    assert where == "attribute (chained)"


def test_partial_count_says_nothing_when_the_stack_says_nothing(origin):
    class Fake(Exception):
        pass

    assert truncation.partial_count(Fake("Response ended prematurely")) == (None, "none")
    # A chunked cut reported by httpx carries neither count in its text.
    reading = truncation.classify(raised(lambda: httpx_mid_chunk(origin.base)))
    assert reading.counted_by == "none"


def test_counted_by_says_where_the_number_came_from(origin):
    """Three sources, three labels: an attribute, a message, and the reader's own count."""
    requests_verdict = truncation.classify(raised(lambda: requests_fin(origin.base)))
    assert requests_verdict.counted_by == "exception"      # chained, but an attribute
    assert requests_verdict.partial == 400
    httpx_verdict = truncation.classify(raised(lambda: httpx_fin(origin.base)))
    assert httpx_verdict.counted_by == "message"           # the number is only in the text
    assert httpx_verdict.partial == 400


def test_partial_bytes_is_none_when_the_stack_says_nothing():
    class Fake(Exception):
        pass

    assert truncation.partial_bytes(Fake("Response ended prematurely")) is None


def test_read_body_raises_a_verdict(origin):
    session = requests.Session()
    try:
        with pytest.raises(truncation.BodyIncomplete) as caught:
            truncation.read_body(session.get, f"{origin.base}/s/cl_short_fin", timeout=2.0)
    finally:
        session.close()
    verdict = caught.value.verdict
    assert verdict.kind == truncation.SHORT
    assert verdict.partial == 400
    assert verdict.retry == "safe"


def test_read_body_returns_the_length_of_a_complete_body(origin):
    session = requests.Session()
    try:
        received = truncation.read_body(session.get, f"{origin.base}/s/cl_exact", timeout=2.0)
    finally:
        session.close()
    assert received == 400


class Keep:
    """A sink that only counts, so a test can see what reached the caller."""

    def __init__(self) -> None:
        self.data = bytearray()

    def write(self, piece: bytes) -> int:
        self.data += piece
        return len(piece)


def test_read_body_keeps_a_body_smaller_than_one_early_read(origin):
    """The regression the chunk size carries.

    A 1 KiB read hands the caller the pieces that arrived before the failure; the same body read
    at 64 KiB yields no piece at all, so a wrapper on the old size would count zero on a body
    that did arrive.
    """
    session = requests.Session()
    small, big = Keep(), Keep()
    try:
        with pytest.raises(truncation.BodyIncomplete):
            truncation.read_body(session.get, f"{origin.base}/s/cl_short_fin", timeout=2.0,
                                 sink=small)
        with pytest.raises(truncation.BodyIncomplete):
            truncation.read_body(session.get, f"{origin.base}/s/cl_short_fin", timeout=2.0,
                                 sink=big, chunk_size=65536)
    finally:
        session.close()
    assert len(small.data) == 384        # what the streamed loop kept on the length cut
    assert len(big.data) == 0            # at 64 KiB this body never fills a piece


def test_the_wrapper_reads_in_pieces_of_the_shipped_size():
    asked: list[int] = []

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *exc) -> bool:
            return False

        def iter_content(self, chunk_size: int):
            asked.append(chunk_size)
            return iter([b"abc"])

    def get(url: str, **kwargs):
        return Response()

    assert truncation.read_body(get, "http://example.invalid/body") == 3
    assert asked == [truncation.CHUNK_SIZE]
    assert truncation.CHUNK_SIZE < 1024


class StubResponse:
    """A streamed response that yields the pieces it is given and then fails."""

    def __init__(self, pieces: list[bytes], failure: BaseException) -> None:
        self.pieces = pieces
        self.failure = failure

    def __enter__(self) -> "StubResponse":
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def iter_content(self, chunk_size: int):
        for piece in self.pieces:
            yield piece
        raise self.failure


def stub_get(pieces: list[bytes], failure: BaseException):
    def get(url: str, **kwargs):
        return StubResponse(pieces, failure)
    return get


def test_read_body_counts_at_the_reader_when_a_body_byte_arrived():
    get = stub_get([b"x" * 100], requests.exceptions.ChunkedEncodingError(
        "Response ended prematurely"))
    with pytest.raises(truncation.BodyIncomplete) as caught:
        truncation.read_body(get, "http://example.invalid/body")
    verdict = caught.value.verdict
    assert verdict.partial == 100
    assert verdict.counted_by == "reader"          # this count is the reader's, not the stack's
    assert "counted at the reader" in verdict.notes


def test_read_body_leaves_partial_none_when_no_body_byte_arrived():
    get = stub_get([], requests.exceptions.ConnectionError("connection refused"))
    with pytest.raises(truncation.BodyIncomplete) as caught:
        truncation.read_body(get, "http://example.invalid/body")
    verdict = caught.value.verdict
    # Nothing was counted, so the count is unknown — not a measured zero.
    assert verdict.partial is None
    assert verdict.counted_by == "none"
    assert "bytes" not in str(caught.value)


def test_a_zero_on_the_exception_stays_a_measured_zero(origin):
    reading = truncation.classify(raised(lambda: http_read_bad_size(origin.base)))
    assert reading.partial == 0
    assert reading.counted_by == "exception"        # the stack said zero, the reader did not


def test_read_body_lets_a_cancellation_through():
    get = stub_get([], asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        truncation.read_body(get, "http://example.invalid/body")


def test_read_body_lets_a_keyboard_interrupt_through():
    get = stub_get([], KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        truncation.read_body(get, "http://example.invalid/body")


def test_read_body_async_reads_a_cut_body_and_raises_the_verdict(origin):
    async def run():
        async with aiohttp.ClientSession() as session:
            await truncation.read_body_async(session.get, f"{origin.base}/s/cl_short_fin",
                                             timeout=aiohttp.ClientTimeout(total=2.0))

    with pytest.raises(truncation.BodyIncomplete) as caught:
        asyncio.run(run())
    verdict = caught.value.verdict
    assert verdict.kind == truncation.SHORT
    assert verdict.partial == 400
    assert "ClientPayloadError" in verdict.classes


def test_read_body_async_returns_the_length_of_a_complete_body(origin):
    async def run():
        async with aiohttp.ClientSession() as session:
            return await truncation.read_body_async(session.get, f"{origin.base}/s/cl_exact",
                                                    timeout=aiohttp.ClientTimeout(total=2.0))

    assert asyncio.run(run()) == 400


def test_read_body_async_lets_a_cancellation_through(origin):
    """The async twin has to let a cancelled task die as cancelled, not as a cut body."""

    async def run() -> str:
        async with aiohttp.ClientSession() as session:
            task = asyncio.create_task(truncation.read_body_async(
                session.get, f"{origin.base}/s/cl_stall",
                timeout=aiohttp.ClientTimeout(total=10.0)))
            await asyncio.sleep(0.25)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                return "CancelledError"
            except truncation.BodyIncomplete:
                return "BodyIncomplete"
            return "returned"

    assert asyncio.run(run()) == "CancelledError"


def test_aiohttp_surfaces_cancellation_as_cancelled_error(origin):
    """The regression the wrapper has to respect: aiohttp's cancelled read raises a
    BaseException, so a wrapper that catches BaseException cannot be cancelled."""

    async def read_stall() -> None:
        timeout = aiohttp.ClientTimeout(total=10.0, sock_read=10.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{origin.base}/s/cl_stall") as response:
                await response.read()

    async def run() -> str:
        task = asyncio.create_task(read_stall())
        await asyncio.sleep(0.25)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return "CancelledError"
        return "no cancellation"

    assert asyncio.run(run()) == "CancelledError"
