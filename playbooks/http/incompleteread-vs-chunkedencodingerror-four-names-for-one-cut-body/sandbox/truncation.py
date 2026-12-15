"""What a client's exception says about a body that arrived short.

The four stacks disagree about the exception they raise, so a service that has to decide
"retry or not" ends up catching four unrelated classes. This module reads the evidence in the
exception chain instead of the class at the top, in the order the evidence deserves to be
trusted:

1. A class in the chain. requests keeps urllib3's ``InvalidChunkLength`` underneath its
   ``ChunkedEncodingError``, and aiohttp keeps ``BadHttpMessage`` underneath its
   ``ClientResponseError``, so a broken chunk frame is named by a class for two of the four
   stacks. No wording is involved.
2. One message pattern, for h11. httpx reports every remote protocol error as
   ``RemoteProtocolError``; a bad chunk header and a cut chunked body differ only in the text
   h11 wrote into that class. The integration tests fail if that text changes.
3. The exception's own attributes, wherever in the chain they sit. ``IncompleteRead`` carries
   ``.partial`` and ``.expected``; a Content-Length cut always leaves an expected count behind,
   so the count and not the message decides that case. The attribute is a bytes object on the
   standard library's class and an int on urllib3's, and either one counts.
4. Nothing, for the standard library's chunked case. A chunk-size line that cannot be parsed
   and a stream that ends where one should start both fail inside ``int(line, 16)``, so when no
   body byte has been committed they arrive as ``IncompleteRead(b'')`` with the same attributes
   and the same message. The module returns ``framing_ambiguous`` for that cell and never
   retries, rather than guess from the offending bytes inside a ``ValueError`` message. Where a
   chunk did arrive before the failure, ``.partial`` and the message carry its bytes (300 in the
   recorded run) and the same class is a cut body; the count, not the parser text, decides.

The module can say that a body ended early, never whether the server acted on the request. That
is why ``with_key`` is its own verdict instead of a quiet yes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

#: Body bytes asked for per read. Small on purpose, and measured: a stream discards the piece a
#: failing read had partly filled, so a reader asking for 64 KiB yields nothing at all on a body
#: cut before the first piece is full, and one asking for 1 KiB yields nothing on a body cut at
#: 400 bytes. At 64 bytes the same cut hands the caller 384 of its 400, which is what the
#: streamed reader in the recorded matrix kept.
CHUNK_SIZE = 64

SHORT = "short_body"
FRAMING = "bad_framing"
AMBIGUOUS = "framing_ambiguous"
RESET = "reset"
STALLED = "stalled"
UNKNOWN = "unknown"

IDEMPOTENT = frozenset({"GET", "HEAD", "OPTIONS", "TRACE", "PUT", "DELETE"})

_TIMEOUTS = frozenset({"TimeoutError", "ReadTimeout", "ConnectTimeout", "ReadTimeoutError",
                       "WriteTimeout", "PoolTimeout"})
# requests raises ConnectionError for a body that stalls, so the outer class name says
# "connection" and the timeout is only visible further down the chain. When the chain is lost on
# the way to a log line, the word requests keeps in the message is the other piece of evidence.
_TIMEOUT_TEXT = ("timed out",)
# Classes that name a framing fault on their own: urllib3 and aiohttp both keep one.
_FRAMING_CLASSES = frozenset({"InvalidChunkLength", "BadHttpMessage", "HttpProcessingError"})
# h11 has one class for every remote protocol error, so its text is the only evidence there.
_FRAMING_TEXT = ("illegal chunk header", "invalid character in chunk size")
_RESET_CLASSES = frozenset({"ConnectionResetError", "BrokenResourceError", "ReadError"})
_SHORT_CLASSES = frozenset({"IncompleteRead", "ClientPayloadError", "RemoteProtocolError",
                            "ProtocolError", "ChunkedEncodingError"})
_RECEIVED = re.compile(r"received (\d+) (?:bytes|of)")
_PARTIAL = re.compile(r"IncompleteRead\((\d+) bytes read")


@dataclass(frozen=True)
class Reading:
    """One exception, read as an event and a decision."""

    kind: str
    classes: tuple[str, ...]                # every class in the chain, outermost first
    partial: int | None                     # body bytes read; None when nobody counted
    retry: str                              # "safe", "with_key", or "no"
    reason: str = ""
    notes: tuple[str, ...] = field(default_factory=tuple)
    counted_by: str = "exception"           # "exception", "message", "reader", or "none"


def chain(exc: BaseException) -> list[BaseException]:
    """The exception and every cause below it, once each."""
    out: list[BaseException] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        out.append(current)
        current = current.__cause__ or current.__context__
    return out


def _text(exc: BaseException) -> str:
    return " ".join(f"{type(item).__name__} {item}" for item in chain(exc))


def _partial_on(item: BaseException) -> int | None:
    """The count one exception carries on ``.partial``, as an int, or None if it carries none.

    The standard library stores the bytes themselves (``b"..."``) and urllib3 stores a count
    (``400``); both are the same fact about the body, so both are read as a length.
    """
    value = getattr(item, "partial", None)
    if isinstance(value, (bytes, bytearray)):
        return len(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def partial_count(exc: BaseException) -> tuple[int | None, str]:
    """Bytes the transport read before the body ended, and where the number was found.

    The second value says which evidence produced the count, because the three have different
    trust: ``"attribute"`` is the count the exception itself carries, ``"attribute (chained)"``
    is the same count one level down (the stdlib re-raises over the exception that holds it),
    ``"message"`` is a number parsed out of the exception's own text, ``"cause message"`` is
    one parsed out of a chained exception's text, and ``"none"`` means nobody reported one.

    The whole chain is searched and the largest count wins: an exception that wraps a failure
    reports what that failure had read, while the outer one can report a smaller number.
    """
    items = chain(exc)
    found = [(position, _partial_on(item)) for position, item in enumerate(items)]
    found = [(position, value) for position, value in found if value is not None]
    if found:
        position, value = max(found, key=lambda pair: pair[1])
        return value, "attribute" if position == 0 else "attribute (chained)"
    for text, where in ((str(exc), "message"),
                        (" ".join(str(item) for item in items[1:]), "cause message")):
        for pattern in (_RECEIVED, _PARTIAL):
            matches = [int(value) for value in pattern.findall(text)]
            if matches:
                return max(matches), where
    return None, "none"


def partial_bytes(exc: BaseException) -> int | None:
    """Just the count from ``partial_count``, for callers that do not need its provenance.

    A zero here is a measurement — the stack said no body byte had been read — and ``None``
    means nobody reported a count at all, which is a different fact and is kept apart from zero.
    """
    return partial_count(exc)[0]


def kind_from(classes: Sequence[str], text: str, *, partials: Sequence[int] = (),
              expected: int | None = None) -> str:
    """The event, named from the classes in the chain first and from one message pattern last.

    ``partials`` are the lengths of the ``.partial`` attributes in the chain and ``expected`` is
    the ``.expected`` count, if the stack sets one; both are passed in so a recorded run can be
    classified by the same rule as a live exception.

    A timeout is looked for before a reset, and in the whole chain rather than at its top:
    requests raises ``ConnectionError`` for a body that stalls, with ``ReadTimeoutError`` and
    ``TimeoutError`` chained underneath it, so a rule that ran the reset classes first could file
    a stall as a connection error on the strength of the outer name. The text is read as well as
    the classes because a chain can be lost before it reaches a log line, and "timed out" is what
    requests keeps in the message when it is.
    """
    names = set(classes)
    lowered = text.lower()
    if names & _FRAMING_CLASSES or any(hint in lowered for hint in _FRAMING_TEXT):
        return FRAMING
    if names & _TIMEOUTS or any(hint in lowered for hint in _TIMEOUT_TEXT):
        return STALLED
    if names & _RESET_CLASSES or "connection reset" in lowered:
        return RESET
    if "IncompleteRead" in names and expected is None and not any(partials):
        # A chunked ending the stdlib cannot name: bad chunk-size line or missing terminator.
        return AMBIGUOUS
    if names & _SHORT_CLASSES:
        return SHORT
    return UNKNOWN


def kind_of(exc: BaseException) -> str:
    """Which event ended the body, named by the evidence in the chain."""
    items = chain(exc)
    partials = [value for value in (_partial_on(item) for item in items) if value is not None]
    expected = next((item.expected for item in items
                     if isinstance(getattr(item, "expected", None), int)), None)
    return kind_from([type(item).__name__ for item in items], _text(exc),
                     partials=partials, expected=expected)


def decide(kind: str, method: str, idempotency_key: bool = False) -> tuple[str, str]:
    """The retry verdict for one kind of ending, and the sentence that explains it."""
    method = method.upper()
    if kind == AMBIGUOUS:
        return "no", "this stack files a broken chunk frame and a cut stream as one exception"
    if kind == FRAMING:
        return "no", "the framing itself is wrong; the same bytes fail again"
    if kind == UNKNOWN:
        return "no", "an unreadable failure is not a retry candidate"
    if method in IDEMPOTENT:
        return "safe", f"{method} can be repeated without a second effect"
    if idempotency_key:
        return "with_key", "a repeat is only safe while the server honors the key"
    return "no", f"{method} may already have run on the server"


def classify(exc: BaseException, *, method: str = "GET",
             idempotency_key: bool = False) -> Reading:
    """One exception, one verdict. A body that ended early never tells you whether the server
    acted on the request, so the method decides whether a retry is allowed."""
    kind = kind_of(exc)
    retry, reason = decide(kind, method, idempotency_key)
    partial, where = partial_count(exc)
    notes = []
    if partial is None:
        notes.append("this stack does not report how many bytes arrived")
    if kind == AMBIGUOUS:
        notes.append("a broken chunk frame and a stream that ended here raise the same exception")
    if partial is None:
        counted_by = "none"
    elif where.startswith("attribute"):
        counted_by = "exception"
    else:
        counted_by = "message"
    return Reading(kind=kind, classes=tuple(type(item).__name__ for item in chain(exc)),
                   partial=partial, retry=retry, reason=reason, notes=tuple(notes),
                   counted_by=counted_by)


def _wrapped(exc: BaseException, received: int, method: str,
             idempotency_key: bool) -> "BodyIncomplete":
    """The verdict for a caught exception, with the reader's own count where the stack has none."""
    verdict = classify(exc, method=method, idempotency_key=idempotency_key)
    if verdict.partial is None and received:
        verdict = Reading(kind=verdict.kind, classes=verdict.classes, partial=received,
                          retry=verdict.retry, reason=verdict.reason,
                          notes=verdict.notes + ("counted at the reader",),
                          counted_by="reader")
    return BodyIncomplete(verdict)


def read_body(get, url: str, *, sink=None, method: str = "GET",
              idempotency_key: bool = False, chunk_size: int = CHUNK_SIZE, **kwargs):
    """One streamed read that raises a verdict instead of a library class.

    ``get`` is a requests method that accepts ``stream=True`` (Session.get, Session.request).
    The body is read in pieces of ``chunk_size`` bytes so the bytes that arrived can be handed
    back with the verdict; at the default of 64 bytes a body far smaller than one socket read is
    still counted, which a 64 KiB read would not do. Raise the size for throughput and accept a
    coarser count. The price of a small piece is that a count taken this way can be short: a
    failing read's partly filled piece is discarded, so the number can be up to one byte less
    than the piece size under what arrived (63 bytes at the default). For httpx use
    ``client.stream`` in the same shape, and for aiohttp ``read_body_async`` beside this
    function.

    Only ``Exception`` is caught, so a keyboard interrupt — a ``BaseException`` — passes
    through untouched: it is not a body that ended early. The byte count keeps the same
    distinction: the reader's own count replaces the missing one only once a body byte arrived,
    so a failure before the body starts reports ``None`` (nobody counted) rather than a zero that
    would read as a measured result.
    """
    received = 0
    try:
        with get(url, stream=True, **kwargs) as response:
            for piece in response.iter_content(chunk_size=chunk_size):
                received += len(piece)
                if sink is not None:
                    sink.write(piece)
    except Exception as exc:  # noqa: BLE001 - every client exception is classified below
        raise _wrapped(exc, received, method, idempotency_key) from exc
    return received


async def read_body_async(get, url: str, *, sink=None, method: str = "GET",
                          idempotency_key: bool = False, **kwargs):
    """The async twin of ``read_body``, for aiohttp's streamed body.

    ``get`` is aiohttp's session method (``session.get``), which is an async context manager,
    and the body is read through ``response.content.iter_any()``.

    Here the ``except Exception`` is not just tidiness: a cancelled aiohttp read raises
    ``asyncio.CancelledError``, which is a ``BaseException``, and a wrapper that caught it would
    leave a task that cannot be cancelled. Catching ``Exception`` is what lets the cancellation
    reach the task that asked for it while a body that ended early still becomes a verdict.
    """
    received = 0
    try:
        async with get(url, **kwargs) as response:
            async for piece in response.content.iter_any():
                received += len(piece)
                if sink is not None:
                    sink.write(piece)
    except Exception as exc:  # noqa: BLE001 - every client exception is classified below
        raise _wrapped(exc, received, method, idempotency_key) from exc
    return received


class BodyIncomplete(Exception):
    """A body that ended early, with the verdict attached."""

    def __init__(self, verdict: Reading) -> None:
        count = (f"{verdict.partial} bytes" if verdict.partial is not None
                 else "no byte count reported")
        super().__init__(f"body incomplete: {verdict.kind}, {count}")
        self.verdict = verdict
