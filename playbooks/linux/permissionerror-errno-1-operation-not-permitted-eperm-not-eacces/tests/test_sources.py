"""Every quotation in the article exists in the saved manual page or Linux 6.12 source window."""
from __future__ import annotations

import probe06


def test_docs_and_source_quotes_verify():
    quotes, missing_docs = probe06.verify_docs()
    source_quotes, missing_source = probe06.verify_sources()
    assert missing_docs == []
    assert missing_source == []
    assert len(quotes) == 17 and len(source_quotes) == 32
    assert all(record["verified"] for record in quotes + source_quotes)


def test_source_quotes_are_inside_their_declared_line_range():
    sources = probe06.SOURCES
    for record in probe06.SOURCE_QUOTES:
        lines = (sources / record["file"]).read_text(encoding="utf-8").splitlines()
        window = lines[record["start"] - 1:record["end"]]
        assert window, record["key"]
        assert record["must"].lower() in "\n".join(window).lower(), record["key"]


def test_doc_quotes_come_from_saved_files():
    for record in probe06.DOC_QUOTES:
        path = probe06.SOURCES / record["file"]
        assert path.exists(), record["file"]
        assert probe06.norm(record["must"]) in probe06.norm(
            path.read_text(encoding="utf-8")), record["key"]
