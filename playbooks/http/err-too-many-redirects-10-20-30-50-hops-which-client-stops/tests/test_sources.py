"""Every quotation in the article exists in the saved page or source window."""
from __future__ import annotations

import json
import pathlib

import probe06

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
SOURCES = ROOT / "sources"


def docs_found():
    quotes, missing = [], []
    for entry in probe06.DOCS:
        key, page, name, must = entry[:4]
        found = must in probe06.clean_text(name)
        quotes.append({"key": key, "page": page, "file": name, "must": must, "found": found})
        if not found:
            missing.append(key)
    return quotes, missing


def sources_found():
    quotes, missing = [], []
    for key, page, rel, start, end, must in probe06.SOURCE_QUOTES:
        lines = (SOURCES / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start - 1:end]
        found = must in "\n".join(chunk)
        quotes.append({"key": key, "page": page, "file": rel, "start": start, "end": end,
                       "must": must, "found": found})
        if not found:
            missing.append(key)
    return quotes, missing


def test_docs_and_source_quotes_verify():
    quotes, missing_docs = docs_found()
    source_quotes, missing_source = sources_found()
    assert missing_docs == []
    assert missing_source == []
    assert len(quotes) == 17 and len(source_quotes) == 21
    assert all(record["found"] for record in quotes + source_quotes)


def test_source_quotes_are_inside_their_declared_line_range():
    for key, page, rel, start, end, must in probe06.SOURCE_QUOTES:
        lines = (SOURCES / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        window = lines[start - 1:end]
        assert window and end >= start, key
        assert must in "\n".join(window), key


def test_sources_record_matches_the_saved_files():
    record = json.loads((RESULTS / "06_sources.json").read_text(encoding="utf-8"))
    assert record["total"] == 38 and record["verified"] == 38
    assert record["docs_total"] == 17 and record["source_total"] == 21
    assert record["missing"] == []
    for row in record["quotes"]:
        assert row["found"] is True, row["key"]
    for row in record["source_quotes"]:
        assert row["found"] is True, row["key"]
        lines = (SOURCES / row["file"]).read_text(encoding="utf-8", errors="replace").splitlines()
        assert row["lines"] == lines[row["start"] - 1:row["end"]], row["key"]
    assert record["total"] == record["docs_total"] + record["source_total"]


def test_named_quotes_sit_in_the_saved_text():
    keys = {row[0]: row for row in probe06.SOURCE_QUOTES}
    rfc = probe06.clean_text("rfc9110.txt")
    assert "A 301 response is heuristically cacheable" in rfc
    assert "MUST NOT change the request method if it performs an automatic redirection" in rfc
    curl = probe06.clean_text("curl_manpage.html")
    assert "By default the limit is set to 50 redirects." in curl
    assert "47 Too many redirects." in curl
    record = keys["chromium_kmax"]
    lines = (SOURCES / record[2]).read_text(encoding="utf-8").splitlines()
    assert "static constexpr int kMaxRedirects = 20;" in "\n".join(lines[record[3] - 1:record[4]])
    record = keys["urllib_const"]
    lines = (SOURCES / record[2]).read_text(encoding="utf-8").splitlines()
    assert "max_redirections = 10" in "\n".join(lines[record[3] - 1:record[4]])
