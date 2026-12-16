"""What a closed WebSocket tells you, read as an event and as a decision.

A close code is not a vocabulary both sides share. It is a value one side wrote into a close
frame and the other side read, or, when no frame was read, an inference the library makes on the
reader's behalf: 1006 is defined by RFC 6455 section 7.1.5 as the code that stands for *no close
frame was received*. Everything that follows treats 1006 as evidence about the frame, not about
the peer, and separates three things a log line usually merges:

``code``
    what the caller was given (``exc.code``, ``ws.close_code``, or 1006 by inference);
``sent``
    the code this side wrote into its own close frame, which is the one the peer may have read;
``read``
    whether a close frame from the peer was accepted at all.

The module decides one thing on top of that reading: whether a reconnect is likely to meet the
same ending, and whether the last message can be known to have been processed. Where 1006 comes
from a transport that vanished, delivery is ``unknown`` and no policy can turn it into a yes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

ABNORMAL = 1006
NO_STATUS = 1005

CLEAN = "clean"
GOING_AWAY = "going_away"
PEER_ERROR = "peer_error"
TOO_BIG = "too_big"
INVALID_PAYLOAD = "invalid_payload"
POLICY = "policy"
PROTOCOL = "protocol"
APPLICATION = "application"
NO_CLOSE_FRAME = "no_close_frame"
PEER_FRAME_REJECTED = "peer_frame_rejected"
KEEPALIVE_LOST = "keepalive_lost"
HANDSHAKE = "handshake_rejected"
OPEN_TIMEOUT = "open_timeout"
UNKNOWN = "unknown"

SETTLED = "settled"
UNKNOWN_DELIVERY = "unknown"
NOT_SENT = "not_sent"

#: kinds where a new connection is likely to meet the same ending, whatever the backoff.
PERMANENT = frozenset({PEER_FRAME_REJECTED, TOO_BIG, INVALID_PAYLOAD, POLICY, PROTOCOL})

#: classes that mean the upgrade never became a WebSocket on our side.
HANDSHAKE_CLASSES = frozenset({"InvalidStatus", "WSServerHandshakeError",
                               "InvalidStatusCode", "InvalidHandshake"})
_TIMEOUT_CLASSES = frozenset({"TimeoutError", "Timeout", "CancelledError"})
#: a keepalive that timed out, named the way each library names it.
_KEEPALIVE_TEXT = ("keepalive ping timeout", "no pong received", "ping timeout", "no pong")
#: a transport that vanished, in the words of the two clients measured here.
_RESET_TEXT = ("connection reset", "reset by peer", "unexpected end of stream",
               "cannot write to closing transport")


@dataclass(frozen=True)
class Verdict:
    """One closed connection, read from the evidence a client keeps."""

    kind: str
    code: int | None
    sent: int | None
    read: bool
    reconnect: bool
    delivery: str
    reason: str = ""


def chain(exc: BaseException) -> list[str]:
    """The classes of an exception chain, outermost first."""
    names, seen, current = [], set(), exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        names.append(type(current).__name__)
        current = current.__cause__ or current.__context__
    return names


_HTTP = re.compile(r"(?:HTTP\s+|\b)(\d{3})(?:[,\s]|$)")


def _status_of(observation: Mapping) -> int | None:
    """The HTTP status of a refused upgrade, from the field or from the message that carries it.

    websockets puts it in ``InvalidStatus``'s text and nowhere else, so a handler that reads only
    attributes cannot tell a 403 from a 503; aiohttp puts it on the exception as well.
    """
    status = observation.get("status")
    if isinstance(status, int):
        return status
    match = _HTTP.search(str(observation.get("message") or ""))
    return int(match.group(1)) if match else None


def _text(observation: Mapping) -> str:
    return " ".join(str(observation.get(key) or "") for key in ("message", "reason")).lower()


def _handshake(observation: Mapping, classes: Iterable[str]) -> Verdict | None:
    names = set(classes)
    if not names & HANDSHAKE_CLASSES:
        return None
    status = _status_of(observation)
    retryable = status is None or status >= 500 or status in {408, 425, 429}
    return Verdict(HANDSHAKE, None, None, False, retryable, NOT_SENT,
                   f"HTTP {status}" if status else "handshake refused")


def _abnormal(observation: Mapping, sent: int | None) -> Verdict:
    """1006: no close frame was accepted, but the reason is in what this side sent."""
    text = _text(observation)
    # A timeout is decided before a reset: a dropped transport and an expired keepalive look
    # the same in a class name, and only one of them is worth reconnecting straight away.
    if any(phrase in text for phrase in _KEEPALIVE_TEXT) or sent == 1011:
        return Verdict(KEEPALIVE_LOST, ABNORMAL, sent, False, True, UNKNOWN_DELIVERY,
                       "keepalive expired")
    if sent in {1002, 1007}:
        return Verdict(PEER_FRAME_REJECTED, ABNORMAL, sent, False, False, SETTLED,
                       "the peer's close frame was refused")
    if any(phrase in text for phrase in _RESET_TEXT):
        return Verdict(NO_CLOSE_FRAME, ABNORMAL, sent, False, True, UNKNOWN_DELIVERY,
                       "transport ended")
    return Verdict(NO_CLOSE_FRAME, ABNORMAL, sent, False, True, UNKNOWN_DELIVERY, "")


def classify(observation: Mapping) -> Verdict:
    """A client observation (the keys ``clients.py`` returns) as a verdict.

    Only the fields a caller really has are used: the code it was given, the code it sent, the
    classes in the exception chain, and the message. Nothing here assumes which library ran.
    """
    classes = list(observation.get("exc") or [])
    handshake = _handshake(observation, classes)
    if handshake is not None:
        return handshake
    code = observation.get("code")
    sent = observation.get("sent_code")
    if code is None:
        text = _text(observation)
        if set(classes) & _TIMEOUT_CLASSES or "timed out" in text:
            return Verdict(OPEN_TIMEOUT, None, sent, False, True, NOT_SENT,
                           "the upgrade never answered")
        return Verdict(UNKNOWN, None, sent, False, True, UNKNOWN_DELIVERY, "")
    code = int(code)
    if code == ABNORMAL:
        return _abnormal(observation, sent)
    read = True
    if code == 1000:
        return Verdict(CLEAN, code, sent, read, False, SETTLED)
    if code in {1001, 1012, 1013}:
        return Verdict(GOING_AWAY, code, sent, read, True, SETTLED)
    if code in {1011, 1014}:
        return Verdict(PEER_ERROR, code, sent, read, True, SETTLED)
    if code == 1009:
        return Verdict(TOO_BIG, code, sent, read, False, SETTLED)
    if code == 1007:
        return Verdict(INVALID_PAYLOAD, code, sent, read, False, SETTLED)
    if code in {1002, 1003, 1010}:
        return Verdict(PROTOCOL, code, sent, read, False, SETTLED)
    if code == 1008:
        return Verdict(POLICY, code, sent, read, False, SETTLED)
    if 4000 <= code <= 4999:
        return Verdict(APPLICATION, code, sent, read, False, SETTLED)
    return Verdict(UNKNOWN, code, sent, read, False, SETTLED, "code outside the registered range")


def guarded(probe: Callable[..., Mapping], *args, **kwargs) -> Verdict:
    """Run a client call and read whatever it produced, including the exception it raised.

    ``Exception`` only: ``asyncio.CancelledError`` is a ``BaseException`` and belongs to the
    caller that cancelled the work, not to this module's verdict.
    """
    try:
        return classify(probe(*args, **kwargs))
    except Exception as exc:                                   # noqa: BLE001 - it is the reading
        return classify({"outcome": "raised", "exc": chain(exc), "message": str(exc)})


def describe(verdict: Verdict) -> str:
    """One line for a log, in the order the evidence deserves."""
    parts = [f"kind={verdict.kind}"]
    if verdict.code is not None:
        parts.append(f"code={verdict.code}")
    if verdict.sent is not None and verdict.sent != verdict.code:
        parts.append(f"sent={verdict.sent}")
    parts.append(f"delivery={verdict.delivery}")
    parts.append("reconnect=yes" if verdict.reconnect else "reconnect=no")
    if verdict.reason:
        parts.append(f"({verdict.reason})")
    return " ".join(parts)
