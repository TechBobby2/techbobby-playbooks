"""Every quotation in the article exists in the saved documentation or source slice."""
from __future__ import annotations

import probe09


def test_docs_and_source_quotes_verify():
    quotes, missing_docs = probe09.verify_docs()
    source_quotes, missing_source = probe09.verify_sources()
    assert missing_docs == []
    assert missing_source == []
    assert len(quotes) == 15 and len(source_quotes) == 26
    assert all(record["verified"] for record in quotes + source_quotes)


def test_source_quotes_are_inside_their_declared_line_range():
    sources = probe09.SOURCES
    for record in probe09.SOURCE_QUOTES:
        lines = (sources / record["file"]).read_text(encoding="utf-8").splitlines()
        window = lines[record["start"] - 1:record["end"]]
        assert window, record["key"]
        assert record["must"].lower() in " ".join(window).lower(), record["key"]
