"""Classify a curl exit code by where the transfer stopped, and decide about retrying it.

The table records what the 62 cells on curl 8.14.1 measured: which layer ended the
transfer, and which retry flag made curl itself retry that failure. A code with no
measured retry flag carries None rather than a guess. The three permanent failures
(22, 58 and 60) carry permanent=True: the broad flag retries them, but retry_plan stops.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ATTEMPT_LINE = re.compile(r"^curl: \((\d+)\) (.*)$")

RETRY_PLAIN = "--retry"
RETRY_CONNREFUSED = "--retry-connrefused"
RETRY_ALL_ERRORS = "--retry-all-errors"


@dataclass(frozen=True)
class Code:
    code: int
    name: str
    layer: str
    retried_by: str | None
    next_step: str
    permanent: bool = False


CODES: dict[int, Code] = {
    0: Code(0, "success", "done", None,
            "The transfer completed."),
    6: Code(6, "Could not resolve host", "dns", None,
            "The name did not resolve: check the hostname, the resolver and proxy DNS."),
    7: Code(7, "Failed to connect to host", "connect", RETRY_CONNREFUSED,
            "Nothing accepted the TCP connection: check the listener, port and firewall."),
    18: Code(18, "Partial file", "http", RETRY_ALL_ERRORS,
            "The response ended cleanly before its length was satisfied: short body."),
    22: Code(22, "HTTP page not retrieved", "http", RETRY_ALL_ERRORS,
            "The transfer finished and --fail turned an HTTP error status into exit 22; "
            "--retry-all-errors retries it, but the fix is the request: this code is "
            "permanent, so stop after the first failure.", permanent=True),
    28: Code(28, "Operation timeout", "connect-or-read", RETRY_PLAIN,
            "A timeout expired: a full accept queue delays connect, a silent peer delays read."),
    35: Code(35, "SSL connect error", "tls", RETRY_ALL_ERRORS,
            "TCP connected; the TLS handshake did not complete."),
    52: Code(52, "Empty reply from server", "http", RETRY_ALL_ERRORS,
            "The request went out and the peer closed with no parseable response (FIN)."),
    56: Code(56, "Failure in receiving network data", "recv", RETRY_ALL_ERRORS,
            "The socket reported an error while receiving: a reset, or a TLS 1.3 alert."),
    58: Code(58, "Problem with the local certificate", "local", RETRY_ALL_ERRORS,
            "curl could not load the certificate or its key before the peer saw a byte; "
            "--retry-all-errors retries it, but the local file is the same next attempt: "
            "this code is permanent, so stop after the first failure.", permanent=True),
    60: Code(60, "Peer certificate cannot be authenticated", "tls-verify", RETRY_ALL_ERRORS,
            "The handshake completed and certificate verification failed; "
            "--retry-all-errors retries it, but the certificate is the same next attempt: "
            "this code is permanent, so stop after the first failure.", permanent=True),
}

UNKNOWN_STEP = "Read the first stderr line: curl names the call that failed."


@dataclass(frozen=True)
class Attempt:
    code: int
    message: str


def classify(code: int) -> Code:
    """Return the recorded entry for an exit code, or an unnamed entry for anything else."""
    entry = CODES.get(code)
    if entry is not None:
        return entry
    return Code(code, "unrecognized exit code", "unknown", None, UNKNOWN_STEP)


def parse_attempts(stderr: str) -> list[Attempt]:
    """Every 'curl: (N) message' line in stderr, in order.

    curl prints one such line per failed attempt when --retry is active, and none for an
    attempt that succeeded. A retried transfer can therefore exit 0 with attempts listed.
    """
    attempts: list[Attempt] = []
    for line in stderr.splitlines():
        match = ATTEMPT_LINE.match(line.strip())
        if match:
            attempts.append(Attempt(int(match.group(1)), match.group(2)))
    return attempts


def retry_plan(code: int, attempts_used: int, max_attempts: int = 3) -> str:
    """'done', 'retry' or 'stop' for this exit code and the number of attempts already made.

    22, 58 and 60 are permanent: the broad flag retries them mechanically, but another
    attempt cannot change the failure, so the plan stops after the first one.
    """
    if code == 0:
        return "done"
    entry = classify(code)
    if entry.permanent:
        return "stop"
    if entry.retried_by is None:
        return "stop"
    if attempts_used >= max_attempts:
        return "stop"
    return "retry"


def curl_retry_flag(code: int) -> str | None:
    """The extra flag curl needs so that its own --retry retries this exit code.

    None means --retry alone already retries it (28) or that no retry was measured.
    """
    entry = classify(code)
    if entry.retried_by in (None, RETRY_PLAIN):
        return None
    return entry.retried_by
