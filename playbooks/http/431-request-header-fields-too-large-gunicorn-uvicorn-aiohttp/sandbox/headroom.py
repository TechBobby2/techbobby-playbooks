"""headroom.py - check a request's header budget against the limits measured in this article.

Standard library only. The limits are the largest values the probes got a 200 for on
Linux 6.12.123-guest-1.2 with gunicorn 27.0.1, uvicorn 0.54.0, aiohttp 3.14.5 and
CPython 3.12.16. "line" and "field" are counted without the trailing CRLF, and "count"
includes the Host header. A server does not always compare the whole line: aiohttp
measures the request target and the field value, so those two sizes are carried by their
own keys (target, field_value) and the method and header name lengths do not shift them.
"""
from __future__ import annotations

import argparse
import sys

# Largest accepted value per dimension (None: no limit was reached in the probe), the
# size that dimension is compared against, and the status a larger one gets. uvicorn's
# h11 path has no per-dimension limit: it counts bytes buffered for an incomplete
# request, so only "buffer" applies to it. gunicorn's two workers measured the same
# default boundaries (the ASGI worker differs only for a setting of 0).
LIMITS = {
    "gunicorn": {"line": 4094, "field": 8188, "count": 100,
                 "code": {"line": 414, "field": 431, "count": 431}},
    "gunicorn_asgi": {"line": 4094, "field": 8188, "count": 100,
                      "code": {"line": 414, "field": 431, "count": 431}},
    "gunicorn_uvicorn_worker": {"line": 65548, "field": None, "count": None,
                                "code": {"line": 400}},
    "uvicorn_httptools": {"line": 65548, "field": None, "count": None,
                          "code": {"line": 400}},
    "uvicorn_h11": {"line": None, "field": None, "count": None, "buffer": 16384,
                    "code": {}},
    "aiohttp": {"target": 8190, "field_value": 8190, "count": 128,
                "code": {"target": 400, "field_value": 400, "count": 400}},
    "http_server": {"line": 65534, "field": 65534, "count": 99,
                    "code": {"line": 414, "field": 431, "count": 431}},
}


def wire_sizes(method: str, target: str, headers: list[tuple[str, str]]) -> dict:
    """The wire sizes the probes measured: request line, target, largest field line and
    value, count, total."""
    line = len(method) + 1 + len(target) + 1 + len("HTTP/1.1")
    field = max((len(name) + 2 + len(value) for name, value in headers), default=0)
    value = max((len(value) for _, value in headers), default=0)
    total = line + 2
    for name, field_value in headers:
        total += len(name) + 2 + len(field_value) + 2
    return {"line": line, "target": len(target), "field": field, "field_value": value,
            "count": len(headers), "total": total + 2}


def evaluate(profile: str, sizes: dict) -> dict:
    """Verdict for one profile: ok, or the first dimension that is over and its status."""
    limits = LIMITS[profile]
    if "buffer" in limits:
        if sizes["total"] <= limits["buffer"]:
            return {"profile": profile, "ok": True, "code": None, "dimension": None,
                    "limit": None, "value": None, "note": "fits the buffer"}
        return {"profile": profile, "ok": None, "code": 400, "dimension": "total",
                "limit": limits["buffer"], "value": sizes["total"],
                "note": "over the buffer: rejected if it arrives in pieces"}
    for dimension in ("line", "target", "field", "field_value", "count"):
        limit = limits.get(dimension)
        if limit is not None and sizes.get(dimension, 0) > limit:
            return {"profile": profile, "ok": False, "code": limits["code"].get(dimension),
                    "dimension": dimension, "limit": limit, "value": sizes[dimension],
                    "note": f"{dimension} {sizes[dimension]} > {limit}"}
    return {"profile": profile, "ok": True, "code": None, "dimension": None, "limit": None,
            "value": None, "note": "fits every limit"}


def evaluate_all(sizes: dict) -> list[dict]:
    return [evaluate(profile, sizes) for profile in LIMITS]


def describe(result: dict) -> str:
    if result["ok"] is True:
        return f"{result['profile']:24} ok   ({result['note']})"
    if result["ok"] is None:
        return f"{result['profile']:24} maybe {result['code']}  {result['note']}"
    return (f"{result['profile']:24} {result['code']}  {result['dimension']} "
            f"{result['value']} > {result['limit']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", choices=sorted(LIMITS))
    parser.add_argument("--method", default="GET", help="request method the line starts with")
    parser.add_argument("--line", type=int, default=14, help="request-line bytes")
    parser.add_argument("--field", type=int, default=10, help="largest field-line bytes")
    parser.add_argument("--field-name", default="X-Test",
                        help="name of the header that owns the largest field line")
    parser.add_argument("--count", type=int, default=2, help="number of header fields")
    parser.add_argument("--total", type=int, default=None,
                        help="whole request bytes (used by the uvicorn h11 buffer)")
    args = parser.parse_args(argv)
    total = args.total if args.total is not None else args.line + args.field + 4
    # A request line is method, space, target, space, HTTP/1.1; a field line is the
    # name, colon, space and value. The two servers that measure only the target or
    # only the value get those sizes from the same three numbers.
    target = max(0, args.line - len(args.method) - len("HTTP/1.1") - 2)
    field_value = max(0, args.field - len(args.field_name) - 2)
    sizes = {"line": args.line, "target": target, "field": args.field,
             "field_value": field_value, "count": args.count, "total": total}
    results = [evaluate(args.profile, sizes)] if args.profile else evaluate_all(sizes)
    for result in results:
        print(describe(result))
    return 0 if all(result["ok"] is not False for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
