"""Classify a TLS handshake failure from the exception the client or the server raises.

The alert number is the only part both ends agree on. OpenSSL reason mnemonics carry
a version-looking prefix (SSLV3_, TLSV1_, TLSV13_) that names the era the alert was
defined in, not the protocol version in use, so the number is read after the prefix
is stripped. The checks for an alert 40 follow the causes measured on the page:
cipher or ciphersuite overlap, signature algorithms, TLS 1.2 client certificate,
then a server-side policy rejection.
"""
from __future__ import annotations

from dataclasses import dataclass

# Alert descriptions from RFC 8446 section 6.2 (TLS 1.3) and RFC 5246 section 7.2.2.
ALERTS: dict[int, str] = {
    0: "close_notify",
    10: "unexpected_message",
    20: "bad_record_mac",
    22: "record_overflow",
    40: "handshake_failure",
    42: "bad_certificate",
    43: "unsupported_certificate",
    44: "certificate_revoked",
    45: "certificate_expired",
    46: "certificate_unknown",
    47: "illegal_parameter",
    48: "unknown_ca",
    49: "access_denied",
    50: "decode_error",
    51: "decrypt_error",
    70: "protocol_version",
    71: "insufficient_security",
    80: "internal_error",
    86: "inappropriate_fallback",
    90: "user_canceled",
    109: "missing_extension",
    110: "unsupported_extension",
    112: "unrecognized_name",
    113: "bad_certificate_status_response",
    115: "unknown_psk_identity",
    116: "certificate_required",
    120: "no_application_protocol",
}

ALERT_NUMBERS: dict[str, int] = {name: number for number, name in ALERTS.items()}

# What the peer's alert means on the client side, before any server-side string is read.
CAUSE_BY_ALERT: dict[int, str] = {
    40: "negotiation",
    42: "certificate-rejected",
    48: "client-certificate-trust",
    70: "protocol-version",
    112: "server-name",
    116: "client-certificate-missing",
    120: "alpn",
}

# Local reasons: the failure happened on this side or was not reported as an alert.
LOCAL_CAUSES: dict[str, str] = {
    "CERTIFICATE_VERIFY_FAILED": "server-certificate-rejected",
    "WRONG_VERSION_NUMBER": "peer-not-tls",
    "UNSUPPORTED_PROTOCOL": "protocol-version",
    "NO_SHARED_CIPHER": "cipher-suite",
    "NO_SUITABLE_SIGNATURE_ALGORITHM": "signature-algorithm",
    "PEER_DID_NOT_RETURN_A_CERTIFICATE": "client-certificate-missing",
    "CALLBACK_FAILED": "callback-rejected",
    "HTTP_REQUEST": "plaintext-on-tls-port",
    "TLSV1_UNRECOGNIZED_NAME": "server-name",
    "SSLV3_ALERT_HANDSHAKE_FAILURE": "negotiation",
    "UNEXPECTED_EOF_WHILE_READING": "unexpected-eof",
}

# What an OpenSSL server prints for the same run: the string is the short answer that
# the client's alert number cannot give.
SERVER_CAUSES: dict[str, str] = {
    "NO_SHARED_CIPHER": "cipher-suite",
    "NO_SUITABLE_SIGNATURE_ALGORITHM": "signature-algorithm",
    "PEER_DID_NOT_RETURN_A_CERTIFICATE": "client-certificate-missing",
    "CERTIFICATE_VERIFY_FAILED": "client-certificate-trust",
    "UNSUPPORTED_PROTOCOL": "protocol-version",
    "CALLBACK_FAILED": "callback-rejected",
    "HTTP_REQUEST": "plaintext-on-tls-port",
    "WRONG_VERSION_NUMBER": "peer-not-tls",
    "SSLV3_ALERT_BAD_CERTIFICATE": "server-certificate-rejected",
    "UNEXPECTED_EOF_WHILE_READING": "unexpected-eof",
}

CHECKS: dict[str, tuple[str, ...]] = {
    "negotiation": (
        "Compare the protocol version ranges: an overlap here answers with alert 70 instead.",
        "Compare the TLS 1.2 cipher list and the TLS 1.3 ciphersuites separately.",
        "Compare signature algorithms: a TLS 1.3 server with no suitable RSA or ECDSA "
        "algorithm sends the same alert 40.",
        "Check whether the server requires a client certificate: TLS 1.2 reports a missing "
        "one as alert 40, while TLS 1.3 sends certificate_required (116) after the handshake.",
        "Check a server-side callback or SNI policy that rejects the handshake by choice.",
    ),
    "protocol-version": (
        "Raise the client's minimum version or lower the server's maximum so the ranges "
        "overlap.",
    ),
    "client-certificate-trust": (
        "Install a client certificate issued by a CA on the server's client CA list.",
    ),
    "client-certificate-missing": (
        "Present a client certificate signed by an accepted CA; with TLS 1.3 the error "
        "surfaces on the first read, after connect() has already returned.",
    ),
    "server-name": (
        "Add the requested name to the server's certificate or SNI configuration.",
    ),
    "certificate-rejected": (
        "Read the client's verify_message; the client rejected the server's certificate.",
    ),
    "alpn": (
        "Offer an application protocol the server advertises.",
    ),
    "server-certificate-rejected": (
        "Read verify_code and verify_message; the failure is local to the client and "
        "no alert was sent by the server.",
    ),
    "peer-not-tls": (
        "Check that the port speaks TLS: a plain HTTP answer is not a TLS alert.",
    ),
    "plaintext-on-tls-port": (
        "Check the client: it sent plaintext (for example an HTTP request) to a TLS port.",
    ),
    "cipher-suite": (
        "Compare cipher lists for TLS 1.2 and ciphersuites for TLS 1.3 separately.",
    ),
    "signature-algorithm": (
        "Compare the signature algorithms each side offers for the certificate key.",
    ),
    "callback-rejected": (
        "Read the server's SNI, ALPN or certificate callback and what it returned.",
    ),
    "unexpected-eof": (
        "Check whether the peer closed the TCP connection without sending close_notify "
        "or an alert: an EOF is not a TLS alert.",
        "At handshake time, check that the port speaks TLS and that the peer stays open "
        "through the ClientHello.",
    ),
    "other": (
        "Read the reason code together with the peer's own error string.",
    ),
}

_PREFIXES = ("SSLV3_ALERT_", "TLSV1_ALERT_", "TLSV13_ALERT_", "SSLV3_", "TLSV1_", "TLSV13_")


@dataclass(frozen=True)
class Failure:
    reason: str | None
    alert: int | None
    alert_name: str | None
    cause: str
    side: str
    phase: str
    post_handshake: bool
    checks: tuple[str, ...]
    message: str


def alert_from_reason(reason: str | None) -> int | None:
    """The alert number inside an OpenSSL reason mnemonic, or None when it is not one."""
    if not isinstance(reason, str):
        return None
    rest = reason.strip().upper()
    if not rest:
        return None
    for prefix in _PREFIXES:
        if rest.startswith(prefix):
            rest = rest[len(prefix):]
            break
    return ALERT_NUMBERS.get(rest.lower())


def alert_name(number: int | None) -> str:
    """The RFC name for an alert number, or 'unknown' for one this module does not map."""
    if number is None:
        return "none"
    return ALERTS.get(number, "unknown")


def alert_record(number: int, level: int = 2) -> bytes:
    """The seven bytes a TLS 1.2 peer puts on the wire for a fatal alert."""
    return b"\x15\x03\x03\x00\x02" + bytes((level, number))


def parse_alert_record(raw: bytes) -> tuple[int, int] | None:
    """(level, description) of a complete plaintext Alert record, or None."""
    if len(raw) != 7 or raw[0] != 21 or raw[3:5] != b"\x00\x02":
        return None
    return raw[5], raw[6]


def _scope(role: str, phase: str) -> None:
    """The two arguments classify() cannot read from the exception; refuse anything else."""
    if role not in ("client", "server"):
        raise ValueError(f"role must be 'client' or 'server', not {role!r}")
    if phase not in ("handshake", "read"):
        raise ValueError(f"phase must be 'handshake' or 'read', not {phase!r}")


def classify(exc: BaseException, *, role: str = "client", phase: str = "handshake") -> Failure | None:
    """Describe a TLS failure; return None for anything that is not one.

    Only Exception subclasses are classified. asyncio.CancelledError and KeyboardInterrupt
    are BaseException and pass through untouched. ``role`` is "client" or "server" and
    ``phase`` is "handshake" or "read"; any other value raises ValueError.
    """
    _scope(role, phase)
    if not isinstance(exc, Exception):
        return None
    reason = getattr(exc, "reason", None)
    if not isinstance(reason, str):
        return None
    reason = reason.strip()
    if not reason:
        return None
    alert = alert_from_reason(reason)
    if role == "server":
        cause = SERVER_CAUSES.get(
            reason, CAUSE_BY_ALERT.get(alert, "other") if alert is not None else "other")
        side = "peer" if alert is not None else "local"
    else:
        cause = CAUSE_BY_ALERT.get(alert, "other") if alert is not None \
            else LOCAL_CAUSES.get(reason, "other")
        side = "peer" if alert is not None else "local"
    return Failure(
        reason=reason,
        alert=alert,
        alert_name=alert_name(alert) if alert is not None else None,
        cause=cause,
        side=side,
        phase=phase,
        post_handshake=phase == "read" and alert is not None,
        checks=CHECKS.get(cause, CHECKS["other"]),
        message=str(exc),
    )


def try_call(func, *, role: str = "client", phase: str = "handshake"):
    """Run func; a TLS failure comes back as a Failure, other exceptions are re-raised.

    except Exception leaves BaseException subclasses alone: a cancelled task and an
    interrupt must not be turned into a handshake classification.
    """
    _scope(role, phase)
    try:
        return func(), None
    except Exception as exc:                        # noqa: BLE001 - classified below
        failure = classify(exc, role=role, phase=phase)
        if failure is None:
            raise
        return None, failure


def is_handshake_failure(exc: BaseException) -> bool:
    """True only for the alert this article is about: handshake_failure, number 40."""
    failure = classify(exc)
    return failure is not None and failure.alert == 40
