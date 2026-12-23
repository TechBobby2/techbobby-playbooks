"""Read the body behind a json.JSONDecodeError: what it is, where parsing stopped, what to log.

    python3 jsonfail.py --status 502 --content-type text/html < body.html
"""
from __future__ import annotations

import argparse
import json
import sys

SAMPLE = 24
HERE = "<<HERE>>"


def classify(body: bytes) -> str:
    """Name the body by its first bytes: empty, white, bom, gzip, html, json, text or binary."""
    if not body:
        return "empty"
    stripped = body.lstrip(b" \t\r\n")
    if not stripped:
        return "white"
    if json.detect_encoding(body) in ("utf-8-sig", "utf-16", "utf-32"):
        return "bom"
    if body.startswith(b"\x1f\x8b"):
        return "gzip"
    if stripped[:1] == b"<":
        return "html"
    if stripped[:1] in (b"{", b"["):
        return "json"
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        return "binary"
    return "text"


def source_encoding(raw: bytes) -> tuple[str, int]:
    """The codec json.loads(bytes) decodes with, and the length of BOM it removes."""
    name = json.detect_encoding(raw)
    if name == "utf-8-sig":
        return "utf-8", 3
    if name == "utf-16":
        return ("utf-16-le" if raw[:2] == b"\xff\xfe" else "utf-16-be"), 2
    if name == "utf-32":
        return ("utf-32-le" if raw[:4] == b"\xff\xfe\x00\x00" else "utf-32-be"), 4
    return name, 0


def byte_offset(text: str, pos: int, encoding: str = "utf-8", bom_bytes: int = 0) -> int:
    """Byte offset of a character index in the original body.

    encoding is the codec the bytes were decoded with and bom_bytes the length of a
    byte order mark that codec removed: json.loads(bytes) decodes first, so exc.doc is
    the decoded text and exc.pos counts its characters.
    """
    return bom_bytes + len(text[:pos].encode(encoding, "surrogatepass"))


def locate(text: str, pos: int) -> tuple[int, int]:
    """Line and column the same way JSONDecodeError counts them."""
    lineno = text.count("\n", 0, pos) + 1
    colno = pos - text.rfind("\n", 0, pos)
    return lineno, colno


def excerpt(text: str, pos: int, width: int = SAMPLE) -> str:
    """Characters around the position, with a marker where parsing stopped."""
    before = text[max(0, pos - width):pos].replace("\n", "\\n").replace("\r", "\\r")
    after = text[pos:pos + width].replace("\n", "\\n").replace("\r", "\\r")
    return f"{before}{HERE}{after}"


def diagnose(body, *, content_type: str | None = None, status: int | None = None,
             width: int = SAMPLE) -> dict:
    """Return a JSON-serialisable report for the body whether it parses or not."""
    if isinstance(body, str):
        raw = body.encode("utf-8", "surrogatepass")
        shown = body
    else:
        raw = bytes(body)
        shown = raw.decode("utf-8", "replace")
    report = {"ok": False, "kind": classify(raw), "bytes": len(raw), "status": status,
              "content_type": content_type, "preview": shown[:60].replace("\n", "\\n"),
              "error": None, "line": None, "column": None, "char": None,
              "byte_offset": None, "snippet": None}
    try:
        value = json.loads(raw) if isinstance(body, (bytes, bytearray)) else json.loads(shown)
    except json.JSONDecodeError as exc:
        report["error"] = exc.msg
        report["line"] = exc.lineno
        report["column"] = exc.colno
        report["char"] = exc.pos
        if isinstance(body, (bytes, bytearray)):
            codec, bom = source_encoding(raw)
        else:
            codec, bom = "utf-8", 0
        report["byte_offset"] = byte_offset(exc.doc, exc.pos, codec, bom)
        report["snippet"] = excerpt(exc.doc, exc.pos, width)
    except UnicodeDecodeError as exc:
        report["kind"] = "binary"
        report["error"] = str(exc)
    else:
        report["ok"] = True
        report["preview"] = repr(value)[:60]
    return report


def describe(body, *, content_type: str | None = None, status: int | None = None,
             width: int = SAMPLE, error: BaseException | None = None) -> str:
    """One log line: status, type, kind, bytes and where parsing stopped.

    error is the exception the caller caught: its message is logged too, and a body
    whose bytes still parse is reported as the bytes parse rather than as valid JSON,
    because the client did fail on the decoded text.
    """
    report = diagnose(body, content_type=content_type, status=status, width=width)
    head = (f"{report['status'] if report['status'] is not None else '?'} "
            f"{report['content_type'] or 'no content-type'} | {report['bytes']} bytes | "
            f"{report['kind']}")
    raised = f"{type(error).__name__}: {error}" if error is not None else ""
    if report["ok"]:
        if raised:
            return f"{head} | client raised {raised} | bytes parse: {report['preview']}"
        return f"{head} | valid JSON: {report['preview']}"
    if report["char"] is not None:
        line = (f"{head} | {report['error']} at line {report['line']}, column "
                f"{report['column']} (char {report['char']}, byte {report['byte_offset']}) | "
                f"{report['snippet']}")
    else:
        line = f"{head} | {report['error']}"
    if raised:
        line += f" | client raised {raised}"
    return line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Describe a body that failed as JSON.")
    parser.add_argument("--status", type=int, default=None)
    parser.add_argument("--content-type", default=None)
    parser.add_argument("--width", type=int, default=SAMPLE)
    args = parser.parse_args(argv)
    body = sys.stdin.buffer.read()
    report = diagnose(body, content_type=args.content_type, status=args.status, width=args.width)
    print(describe(body, content_type=args.content_type, status=args.status, width=args.width))
    if not report["ok"]:
        print(f"kind={report['kind']} bytes={report['bytes']} "
              f"line={report['line']} column={report['column']} char={report['char']} "
              f"byte_offset={report['byte_offset']}")
        print("preview:", report["preview"])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
