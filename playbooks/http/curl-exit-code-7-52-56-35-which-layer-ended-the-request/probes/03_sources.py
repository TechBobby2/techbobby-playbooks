"""Verify every quotation against the saved curl 8.14.1 manual (sources/curl-manual.txt)."""
from __future__ import annotations

import hashlib
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
SOURCES = HERE.parent / "sources"
MANUAL = SOURCES / "curl-manual.txt"

QUOTES = [
    ("exit_6", "Could not resolve host. The given remote host could not be resolved."),
    ("exit_7", "Failed to connect to host."),
    ("exit_18", "Partial file. Only a part of the file was transferred."),
    ("exit_22", "HTTP page not retrieved. The requested URL was not found or returned another "
                "error with the HTTP error code being 400 or above. This return code only "
                "appears if --fail is used."),
    ("exit_28", "Operation timeout. The specified time-out period was reached according to "
                "the conditions."),
    ("exit_35", "SSL connect error. The SSL handshaking failed."),
    ("exit_52", "The server did not reply anything, which here is considered an error."),
    ("exit_56", "Failure in receiving network data."),
    ("exit_58", "Problem with the local certificate."),
    ("exit_60", "Peer certificate cannot be authenticated with known CA certificates."),
    ("exit_98", "A client-side certificate is required to complete the TLS handshake."),
    ("retry_transient", "Transient error means either: a timeout, an FTP 4xx response code "
                        "or an HTTP 408, 429, 500, 502, 503 or 504 response code."),
    ("retry_backoff", "When curl is about to retry a transfer, it first waits one second and "
                      "then for all forthcoming retries it doubles the waiting time until it "
                      "reaches 10 minutes, which then remains the set fixed delay time "
                      "between the rest of the retries."),
    ("retry_all", "Retry on any error. This option is used together with --retry."),
    ("retry_connrefused", "In addition to the other conditions, consider ECONNREFUSED as a "
                          "transient error too for --retry."),
    ("retry_all_warning", "This option is the \"sledgehammer\" of retrying. Do not use this "
                          "option by default (for example in your curlrc), there may be "
                          "unintended consequences such as sending or receiving duplicate "
                          "data."),
]


def build_index(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace and remember which line of the original each character came from."""
    chars: list[str] = []
    lines: list[int] = []
    line_no = 1
    last_space = True
    for char in text:
        if char == "\n":
            line_no += 1
        if char.isspace():
            if not last_space:
                chars.append(" ")
                lines.append(line_no)
                last_space = True
        else:
            chars.append(char)
            lines.append(line_no)
            last_space = False
    return "".join(chars), lines


def main() -> None:
    raw = MANUAL.read_text(encoding="utf-8")
    collapsed, line_map = build_index(raw)
    quotes = []
    missing = []
    for key, sentence in QUOTES:
        wanted = " ".join(sentence.split())
        at = collapsed.find(wanted)
        found = at != -1
        record = {"key": key, "kind": "manual", "file": MANUAL.name,
                  "quote": wanted, "found": found}
        if found:
            record["line_start"] = line_map[at]
            record["line_end"] = line_map[at + len(wanted) - 1]
        else:
            missing.append(key)
        quotes.append(record)
    out = {"total": len(quotes), "verified": len(quotes) - len(missing), "missing": missing,
           "sha256": hashlib.sha256(MANUAL.read_bytes()).hexdigest(),
           "bytes": MANUAL.stat().st_size, "lines": len(raw.splitlines()),
           "quotes": quotes}
    dest = HERE.parent / "results" / "03_sources.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{out['verified']}/{out['total']} quotations verified; missing: {missing}")
    for record in quotes:
        where = (f"lines {record['line_start']}-{record['line_end']}"
                 if "line_start" in record else "NOT FOUND")
        print(f"  {record['key']:<20} {where:<14} {record['quote'][:64]!r}")


if __name__ == "__main__":
    main()
