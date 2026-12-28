#!/usr/bin/env python3
"""hopscope: read a redirect error, name the client and say whether a hop count fits its cap.

Standard library only. It does not send requests; it compares what a client printed (or a
redirect count you give it) with the defaults recorded in the article.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

# The configured default each client documents or ships for its own cap.
LIMITS: dict[str, int] = {
    "urllib": 10, "requests": 30, "httpx": 20, "aiohttp": 10, "curl": 50, "chromium": 20,
}
# The largest redirect chain that actually returned the final 200 in the recorded runs.
LARGEST_CHAIN: dict[str, int] = {
    "urllib": 10, "requests": 30, "httpx": 20, "aiohttp": 9, "curl": 50, "chromium": 19,
}
EXIT_CODES: dict[str, int] = {"curl": 47}
CODES = (301, 302, 303, 307, 308)
SAFE_METHODS = ("GET", "HEAD")
# RFC 9110 says 301 and 302 "MAY change the request method from POST to GET", 303 turns
# any method except HEAD into GET, and 307/308 say the method MUST NOT change.
_POST_TO_GET = (301, 302, 303)
_KEEP_BODY = (307, 308)

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("requests", re.compile(r"Exceeded \d+ redirects\.?", re.I)),
    ("httpx", re.compile(r"Exceeded maximum allowed redirects\.?", re.I)),
    ("urllib", re.compile(r"returned a redirect error that would lead to an infinite loop",
                          re.I)),
    ("curl", re.compile(r"Maximum \(\d+\) redirects followed|CURLE_TOO_MANY_REDIRECTS|"
                        r"Number of redirects hit maximum amount|curl: \(47\)", re.I)),
    ("chromium", re.compile(r"(?:net::)?ERR_TOO_MANY_REDIRECTS", re.I)),
    ("aiohttp", re.compile(r"aiohttp\.client_exceptions\.TooManyRedirects|"
                           r"^\d+, message='', url=", re.I)),
)
SAMPLES = (
    "requests.exceptions.TooManyRedirects: Exceeded 30 redirects.",
    "httpx.TooManyRedirects: Exceeded maximum allowed redirects.",
    "curl: (47) Maximum (50) redirects followed",
    "urllib.error.HTTPError: HTTP Error 302: The HTTP server returned a redirect error "
    "that would lead to an infinite loop.",
)


def classify(text: str) -> str:
    """Name the client whose redirect error this text is, or 'unknown'.

    Every pattern is tried on the text. A text that matches two different clients is
    ambiguous and raises ValueError instead of returning the first match.
    """
    hits = [client for client, pattern in PATTERNS if pattern.search(text)]
    if len(hits) > 1:
        raise ValueError("ambiguous: multiple client redirect errors matched")
    return hits[0] if hits else "unknown"


def limit_of(client: str) -> int:
    if client not in LIMITS:
        raise ValueError(f"unknown client: {client!r}")
    return LIMITS[client]


def largest_chain(client: str) -> int:
    if client not in LARGEST_CHAIN:
        raise ValueError(f"unknown client: {client!r}")
    return LARGEST_CHAIN[client]


def next_method(code: int, method: str = "GET") -> str:
    """The method clients send on the next request after `code` for `method`."""
    if code not in CODES:
        raise ValueError(f"not a redirect status: {code!r}")
    method = method.upper()
    if method in SAFE_METHODS:
        return method
    if code in _POST_TO_GET:
        return "GET"
    return method


def body_kept(code: int) -> bool:
    """True when the request body is resent after this status code."""
    if code not in CODES:
        raise ValueError(f"not a redirect status: {code!r}")
    return code in _KEEP_BODY


def followable(code: int, has_location: bool = True) -> bool:
    """True only for the five redirect codes, and only when a Location header is present."""
    return bool(has_location) and code in CODES


def gate(client: str, redirects: int, limit: int | None = None) -> str:
    """'within' when a chain of this length is followed to the end, else 'over-cap'.

    Without `limit` the measured default edge in LARGEST_CHAIN applies. With `limit` (the
    cap parsed from an error line, or a custom setting) the edge moves by the same gap
    that separates LIMITS from LARGEST_CHAIN for that client: aiohttp and Chromium stop
    one hop before their number. A limit of 0 is valid: curl --max-redirs 0 prints
    "Maximum (0) redirects followed", and the first hop is already over that cap.
    """
    if client not in LARGEST_CHAIN:
        raise ValueError(f"unknown client: {client!r}")
    if redirects < 0:
        raise ValueError("redirects must be zero or positive")
    if limit is None:
        edge = LARGEST_CHAIN[client]
    else:
        if limit < 0:
            raise ValueError("limit must be non-negative")
        edge = limit - (LIMITS[client] - LARGEST_CHAIN[client])
    return "within" if redirects <= edge else "over-cap"


def parse_error(text: str) -> dict:
    """Pull the client, its cap and any exit code out of one error line."""
    client = classify(text)
    if client == "unknown":
        raise ValueError("no known redirect error in the text")
    out: dict = {"client": client, "limit": LIMITS[client],
                 "largest_chain": LARGEST_CHAIN[client]}
    match = re.search(r"Maximum \((\d+)\) redirects followed", text, re.I)
    if match:
        out["limit"] = int(match.group(1))
    match = re.search(r"Exceeded (\d+) redirects", text, re.I)
    if match:
        out["limit"] = int(match.group(1))
    if client in EXIT_CODES:
        out["exit_code"] = EXIT_CODES[client]
    return out


def explain(text: str, redirects: int | None = None) -> dict:
    """Combine parse_error() with an optional hop count and a next step."""
    record = parse_error(text)
    client = record["client"]
    if redirects is None:
        record["gate"] = "unknown"
        record["action"] = "count the hops with curl -L -w %{num_redirects}; then rerun with --redirects"
        return record
    record["redirects"] = redirects
    record["gate"] = gate(client, redirects, record["limit"])
    if record["gate"] == "within":
        if client == "urllib":
            record["action"] = (f"the chain fits urllib's {record['limit']}-redirect cap; "
                                "a two-URL loop trips max_repeats=4 after 9 requests")
        else:
            record["action"] = "the chain fits this client; the failure is not the hop cap"
    elif client == "urllib":
        record["action"] = "urllib's cap is the class attribute; a loop of two URLs trips max_repeats=4 first"
    elif client == "chromium":
        record["action"] = "fixed cap kMaxRedirects=20; fix the Location the browser keeps following"
    else:
        record["action"] = "raise max_redirects only after you have found which Location repeats"
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Redirect hop-cap helper")
    parser.add_argument("--text", help="one client error line")
    parser.add_argument("--client", choices=sorted(LIMITS))
    parser.add_argument("--redirects", type=int)
    parser.add_argument("--code", type=int)
    parser.add_argument("--exit-code", type=int)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.exit_code is not None:
        name = next((c for c, code in EXIT_CODES.items() if code == args.exit_code), None)
        result = {"exit_code": args.exit_code,
                  "client": name, "meaning": "too many redirects" if name else "unknown"}
        print(json.dumps(result) if args.json else f"exit {args.exit_code}: {result['meaning']}")
        return 0 if name else 2
    if args.text is not None:
        try:
            result = explain(args.text, args.redirects)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps(result) if args.json else
              f"{result['client']} limit {result['limit']} largest chain "
              f"{result['largest_chain']}: {result['gate']}")
        return 0
    if args.client is not None:
        if args.redirects is None:
            print(json.dumps({"client": args.client, "limit": LIMITS[args.client],
                              "largest_chain": LARGEST_CHAIN[args.client]}))
            return 0
        print(gate(args.client, args.redirects))
        return 0
    if args.code is not None:
        try:
            print(next_method(args.code, "POST") if not args.json else json.dumps(
                {"code": args.code, "next_method_from_POST": next_method(args.code, "POST"),
                 "body_kept": body_kept(args.code)}))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    for line in SAMPLES:
        record = parse_error(line)
        print(f"{record['client']:8} limit {record['limit']:2}  {line[:60]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
