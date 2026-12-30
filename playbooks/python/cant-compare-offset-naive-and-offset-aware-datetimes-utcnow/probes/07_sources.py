#!/usr/bin/env python3
"""Verify every quoted documentation passage and source line range against the saved files."""
from __future__ import annotations

import html
import json
import pathlib
import re
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DOCS = ROOT / "sources" / "docs"
SRC = ROOT / "sources" / "src"
OUT = ROOT / "results" / "05_sources.json"

DOC_QUOTES = [
    {"key": "naive", "file": "library_datetime.html", "page": "Python 3.12 docs, datetime",
     "must": "A naive object does not contain enough information to unambiguously locate "
             "itself relative to other date/time objects."},
    {"key": "aware", "file": "library_datetime.html", "page": "Python 3.12 docs, datetime",
     "must": "An aware object represents a specific moment in time that is not open to "
             "interpretation."},
    {"key": "never_equal", "file": "library_datetime.html", "page": "Python 3.12 docs, datetime",
     "must": "Naive and aware datetime objects are never equal."},
    {"key": "order_typeerror", "file": "library_datetime.html",
     "page": "Python 3.12 docs, datetime",
     "must": "Order comparison between naive and aware datetime objects raises TypeError."},
    {"key": "changed33", "file": "library_datetime.html", "page": "Python 3.12 docs, datetime",
     "must": "Changed in version 3.3: Equality comparisons between aware and naive "
             "datetime instances don't raise TypeError."},
    {"key": "timestamp_naive", "file": "library_datetime.html",
     "page": "Python 3.12 docs, datetime",
     "must": "Naive datetime instances are assumed to represent local time and this method "
             "relies on platform C functions to perform the conversion."},
    {"key": "astimezone_naive", "file": "library_datetime.html",
     "page": "Python 3.12 docs, datetime",
     "must": "If self is naive, it is presumed to represent time in the system time zone."},
    {"key": "utcnow_deprecated", "file": "library_datetime.html",
     "page": "Python 3.12 docs, datetime",
     "must": "Deprecated since version 3.12: Use datetime.now() with UTC instead."},
    {"key": "fromtimestamp", "file": "library_datetime.html",
     "page": "Python 3.12 docs, datetime",
     "must": "If optional argument tz is None or not specified, the timestamp is converted "
             "to the platform's local date and time, and the returned datetime object is "
             "naive."},
    {"key": "sqlite_converters", "file": "library_sqlite3.html",
     "page": "Python 3.12 docs, sqlite3",
     "must": "The default adapters and converters are deprecated as of Python 3.12."},
    {"key": "sqlite_offset", "file": "library_sqlite3.html", "page": "Python 3.12 docs, sqlite3",
     "must": "The default \u201ctimestamp\u201d converter ignores UTC offsets in the database and "
             "always returns a naive datetime.datetime object."},
    {"key": "whatsnew_utcnow", "file": "whatsnew_312.html",
     "page": "Python 3.12 what's new",
     "must": "datetime.datetime's utcnow() and utcfromtimestamp() are deprecated and will "
             "be removed in a future version."},
]

SOURCE_QUOTES = [
    {"key": "cmp_error", "file": "Modules__datetimemodule.c", "start": 5953, "end": 5963,
     "must": "result = Py_NewRef(Py_False);"},
    {"key": "sub_error", "file": "Modules__datetimemodule.c", "start": 5620, "end": 5624,
     "must": "can't subtract offset-naive"},
    {"key": "timestamp", "file": "Lib__pydatetime.py", "start": 1928, "end": 1934,
     "must": "def timestamp(self):"},
    {"key": "utcnow", "file": "Lib__pydatetime.py", "start": 1823, "end": 1834,
     "must": "def utcnow(cls):"},
    {"key": "sqlite_adapter", "file": "Lib_sqlite3_dbapi2.py", "start": 75, "end": 90,
     "must": "def convert_timestamp(val):"},
    {"key": "allow_mixed", "file": "Lib__pydatetime.py", "start": 2198, "end": 2202,
     "must": "if allow_mixed:"},
]


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([.,;:])", r"\1", text)
    text = text.replace(" 's", "'s")
    return text


def doc_text(path: pathlib.Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"<script.*?</script>", " ", raw, flags=re.S)
    raw = re.sub(r"<style.*?</style>", " ", raw, flags=re.S)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return norm(html.unescape(raw))


def main() -> None:
    quotes = []
    missing = []
    for item in DOC_QUOTES:
        text = doc_text(DOCS / item["file"])
        needle = norm(item["must"])
        found = needle in text
        if found:
            at = text.index(needle)
            quotes.append({"key": item["key"], "file": item["file"], "page": item["page"],
                           "quote": text[at:at + len(needle)], "must": item["must"],
                           "chars": len(needle), "found": True,
                           "context": text[max(0, at - 60):at + len(needle) + 60]})
        else:
            missing.append({"key": item["key"], "file": item["file"], "must": item["must"]})
    source_quotes = []
    for item in SOURCE_QUOTES:
        lines = (SRC / item["file"]).read_text(encoding="utf-8", errors="replace").splitlines()
        window = lines[item["start"] - 1:item["end"]]
        joined = "\n".join(line.rstrip() for line in window)
        ok = item["must"] in joined
        record = {"key": item["key"], "file": item["file"], "start": item["start"],
                  "end": item["end"], "lines": window, "must": item["must"], "found": ok}
        if ok:
            source_quotes.append(record)
        else:
            missing.append({"key": item["key"], "file": item["file"], "must": item["must"]})
    payload = {
        "docs_total": len(DOC_QUOTES), "source_total": len(SOURCE_QUOTES),
        "total": len(DOC_QUOTES) + len(SOURCE_QUOTES),
        "verified": len(quotes) + len(source_quotes),
        "missing": missing, "quotes": quotes, "source_quotes": source_quotes,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(quotes)}/{len(DOC_QUOTES)}, source {len(source_quotes)}/{len(SOURCE_QUOTES)}, "
          f"missing {len(missing)}")
    for item in missing:
        print("  MISSING", item["key"], item["file"], "|", item["must"][:90])
    for record in source_quotes:
        first = next((line.strip() for line in record["lines"] if line.strip()), "")
        print(f"  src {record['key']:14} {record['file']}:{record['start']}-{record['end']} "
              f"| {first[:80]}")


if __name__ == "__main__":
    main()
