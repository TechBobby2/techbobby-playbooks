"""Every quotation in results/05_sources.json exists in its saved page or source window."""
from __future__ import annotations

import html
import json
import pathlib
import re
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
SOURCES = ROOT / "sources"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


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


def test_source_record_counts():
    record = load("05_sources")
    assert record["docs_total"] == 12
    assert record["source_total"] == 12
    assert record["total"] == 24
    assert record["verified"] == 24
    assert record["missing"] == []
    assert len(record["quotes"]) == 12 and len(record["source_quotes"]) == 12


def test_documentation_passages_are_in_the_saved_pages():
    record = load("05_sources")
    for quote in record["quotes"]:
        assert quote["found"] is True, quote["key"]
        text = doc_text(SOURCES / "docs" / quote["file"])
        assert norm(quote["must"]) in text, quote["key"]
        assert norm(quote["quote"]) in text, quote["key"]


def test_source_line_ranges_hold_their_quote():
    record = load("05_sources")
    for quote in record["source_quotes"]:
        assert quote["found"] is True, quote["key"]
        lines = (SOURCES / "src" / quote["file"]).read_text(
            encoding="utf-8", errors="replace").splitlines()
        window = lines[quote["start"] - 1:quote["end"]]
        joined = "\n".join(line.rstrip() for line in window)
        assert quote["start"] <= quote["end"], quote["key"]
        assert quote["must"] in joined, quote["key"]
        assert [line.rstrip() for line in quote["lines"]] == [line.rstrip() for line in window], (
            quote["key"])
