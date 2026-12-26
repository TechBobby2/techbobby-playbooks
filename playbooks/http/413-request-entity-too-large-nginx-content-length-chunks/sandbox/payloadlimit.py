"""Find which layer rejects an oversized request and name the 413 you received.

Standard library only. Run the CLI for a layer plan and sample classifications.
"""
from __future__ import annotations

import argparse
import json
import re

NGINX_DEFAULT = 1024 * 1024
AIOHTTP_DEFAULT = 1024 * 1024
STARLETTE_MAX_PART = 1024 * 1024
STARLETTE_SPOOL = 1024 * 1024
KIB = 1024
MIB = 1024 * 1024
GIB = 1024 * 1024 * 1024

CLOUDFLARE_PLANS = {
    "free": 100 * MIB,
    "pro": 100 * MIB,
    "business": 200 * MIB,
    "enterprise": 5000 * MIB,
}

SIZE_SUFFIXES = {"": 1, "k": KIB, "m": MIB, "g": GIB}


def parse_size(text: str | int) -> int:
    """Parse an nginx-style size such as 1m into bytes. Zero means the check is off."""
    if isinstance(text, int):
        return text
    match = re.fullmatch(r"\s*(\d+)\s*([kKmMgG]?)\s*", str(text))
    if not match:
        raise ValueError(f"not a size: {text!r}")
    return int(match.group(1)) * SIZE_SUFFIXES[match.group(2).lower()]


def nginx_limit(config: str, default: int = NGINX_DEFAULT) -> int:
    """Return the last client_max_body_size in a config snippet, or nginx's default (1m).

    It is a text scan, not an nginx config parser: the last match wins wherever it sits (a
    server-level 1m written after a location's 25m returns 1m), and a commented line such as
    "# client_max_body_size 2m;" is read like any other.
    """
    values = re.findall(r"client_max_body_size\s+(\d+[kKmMgG]?)\s*;", config)
    return parse_size(values[-1]) if values else default


def layer_plan(nginx: int | str | None = NGINX_DEFAULT,
               aiohttp: int | str | None = AIOHTTP_DEFAULT,
               cloudflare_plan: str | None = None) -> dict:
    """List the layers that can refuse a body, in the order a request meets them.

    The plan names the smallest limit (lowest_limit), which is the ceiling the whole stack
    accepts at best. The smallest limit is not always the layer that answers first: a 30 MiB
    body meets nginx at 25 MiB before aiohttp at 1 MiB, and Cloudflare at 100 MiB answers a
    150 MiB body before nginx sees it. Call first_to_reject(plan, size_bytes) for that.
    """
    layers: list[dict] = []
    if cloudflare_plan is not None:
        key = cloudflare_plan.lower()
        if key in CLOUDFLARE_PLANS:
            layers.append({"layer": "cloudflare", "limit_bytes": CLOUDFLARE_PLANS[key],
                           "when": "edge, before the origin"})
    if nginx is not None:
        limit = parse_size(nginx)
        if limit:
            layers.append({"layer": "nginx", "limit_bytes": limit,
                           "when": "header-time for Content-Length; chunk-time for chunked"})
    if aiohttp is not None:
        limit = parse_size(aiohttp)
        if limit:
            layers.append({"layer": "aiohttp", "limit_bytes": limit,
                           "when": "read-time (request.read(), post() or multipart())"})
    if not layers:
        return {"layers": [], "lowest_limit": None, "lowest_limit_bytes": None,
                "lowest_limit_when": None, "unlimited": True}
    lowest = min(layers, key=lambda item: item["limit_bytes"])
    return {"layers": layers, "lowest_limit": lowest["layer"],
            "lowest_limit_bytes": lowest["limit_bytes"],
            "lowest_limit_when": lowest["when"], "unlimited": False}


def first_to_reject(plan: dict, size_bytes: int) -> dict:
    """Walk the plan's layers in request order; return the first limit below size_bytes.

    accepted is True when every layer lets a body of size_bytes through.
    """
    for item in plan["layers"]:
        if item["limit_bytes"] < size_bytes:
            return {"layer": item["layer"], "limit_bytes": item["limit_bytes"],
                    "when": item["when"], "accepted": False}
    return {"layer": None, "limit_bytes": None, "when": None, "accepted": True}


PATTERNS = (
    ("nginx-body-log", re.compile(r"client intended to send too large body: (\d+) bytes")),
    ("nginx-chunked-log", re.compile(
        r"client intended to send too large chunked body: (\d+)\+(\d+) bytes")),
    ("aiohttp-body", re.compile(r"Maximum request body size (\d+) exceeded\.")),
    ("starlette-part", re.compile(r"Part exceeded maximum size of (\d+)KB\.")),
    ("starlette-field", re.compile(r"Field exceeded maximum size of (\d+)KB\.")),
)

NEXT_STEP = {
    "nginx-413": "raise client_max_body_size in the server or location block, or send smaller parts",
    "aiohttp-body": "raise client_max_size on the Application or send smaller parts",
    "starlette-part": "raise max_part_size in request.form(max_part_size=...) or send a file part",
    "starlette-field": "raise max_part_size in request.form(max_part_size=...) or shorten the field",
    "generic-413": "413 with none of the measured messages: a custom error_page or another "
                   "release. Check the Server header and the proxy log, save the exact body, and "
                   "add its regex to PATTERNS so the next one is named",
    "accepted": "no 413 in this response; check whether another layer rejected the request earlier",
    "other": "not a body-limit response",
}


def classify(status: int | None, body: str = "", server: str = "") -> str:
    """Name the sender and mechanism from the status, body and Server header.

    PATTERNS is checked first, so an added (kind, regex) pair wins over the header and status
    fallback. A body no pattern knows (another nginx release, a translated page, a custom
    error_page without the word nginx or without a Server header) falls back to nginx-413 when
    the header or body says nginx, otherwise to generic-413.
    """
    body = body or ""
    for kind, pattern in PATTERNS:
        if pattern.search(body):
            if kind == "nginx-chunked-log":
                return "nginx-chunked-log"
            if kind == "nginx-body-log":
                return "nginx-body-log"
            return kind
    if status == 413:
        if "nginx" in (server or "").lower() or "nginx" in body.lower():
            return "nginx-413"
        return "generic-413"
    if status == 200:
        return "accepted"
    return "other"


def limit_from_body(body: str) -> int | None:
    """Return the byte limit a response body names, or None when it does not."""
    body = body or ""
    for kind, pattern in PATTERNS:
        match = pattern.search(body)
        if not match:
            continue
        if kind in ("starlette-part", "starlette-field"):
            return int(match.group(1)) * KIB
        if kind == "nginx-chunked-log":
            return int(match.group(1)) + int(match.group(2))
        return int(match.group(1))
    return None


def explain(status: int | None, body: str = "", server: str = "") -> dict:
    """One dictionary for logs: kind, named limit, next step."""
    kind = classify(status, body, server)
    limit = limit_from_body(body) if kind in ("aiohttp-body", "starlette-part",
                                               "starlette-field") else None
    step = NEXT_STEP.get(kind) or (NEXT_STEP["generic-413"] if status == 413
                                   else NEXT_STEP["other"])
    return {"status": status, "kind": kind, "limit_bytes": limit,
            "server": server or None, "next": step}


def format_size(value: int | None) -> str:
    if value is None:
        return "unknown"
    if value >= MIB and value % MIB == 0:
        return f"{value // MIB} MiB"
    if value >= KIB and value % KIB == 0:
        return f"{value // KIB} KiB"
    return f"{value} bytes"


def format_plan(plan: dict, size_bytes: int | None = None) -> str:
    if plan["unlimited"]:
        return "layers: none configured; no body limit in this stack"
    parts = [f"{item['layer']}={format_size(item['limit_bytes'])}" for item in plan["layers"]]
    line = (f"layers: {', '.join(parts)} -> lowest limit: {plan['lowest_limit']} at "
            f"{format_size(plan['lowest_limit_bytes'])} ({plan['lowest_limit_when']})")
    if size_bytes is not None:
        hit = first_to_reject(plan, size_bytes)
        if hit["accepted"]:
            line += f"; {format_size(size_bytes)}: accepted by every layer"
        else:
            line += (f"; {format_size(size_bytes)}: {hit['layer']} rejects first at "
                     f"{format_size(hit['limit_bytes'])}")
    return line


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", default="1m", help="client_max_body_size value or 0")
    parser.add_argument("--aiohttp", default=str(AIOHTTP_DEFAULT),
                        help="aiohttp client_max_size in bytes, or 0 to disable")
    parser.add_argument("--cloudflare", default=None,
                        help="free, pro, business or enterprise")
    parser.add_argument("--size", default=None,
                        help="a request body size such as 30m; names the layer it meets first")
    parser.add_argument("--status", type=int, default=None)
    parser.add_argument("--body", default="")
    parser.add_argument("--server", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    plan = layer_plan(args.nginx, args.aiohttp, args.cloudflare)
    if args.status is not None:
        result = explain(args.status, args.body, args.server)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"{result['kind']}: limit {format_size(result['limit_bytes'])}; {result['next']}")
        return 0
    size = parse_size(args.size) if args.size is not None else None
    if args.json:
        payload = dict(plan)
        if size is not None:
            payload["size_bytes"] = size
            payload["first_for_size"] = first_to_reject(plan, size)
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    print(format_plan(plan, size))
    samples = [
        (413, "<html><head><title>413 Request Entity Too Large</title></head>"
              "<body><center><h1>413 Request Entity Too Large</h1></center>"
              "<hr><center>nginx/1.26.3</center></body></html>", "nginx/1.26.3"),
        (413, "Maximum request body size 1048576 exceeded.", ""),
        (400, '{"detail":"Part exceeded maximum size of 1024KB."}', ""),
    ]
    for status, body, server in samples:
        result = explain(status, body, server)
        print(f"{status} {result['kind']}: limit {format_size(result['limit_bytes'])}; "
              f"{result['next']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
