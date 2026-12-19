"""The quotation record checked against the source files kept under sources/."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SOURCES = HERE / "sources"
RECORD = json.loads((HERE / "results" / "06_sources.json").read_text(encoding="utf-8"))
QUOTES = RECORD["quotes"]


def source_text(name: str) -> str:
    return (SOURCES / name).read_text(encoding="utf-8", errors="replace")


def page_text(name: str) -> str:
    raw = source_text(name)
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw))


def pattern(quote: str) -> re.Pattern:
    return re.compile(r"\s+".join(re.escape(word) for word in quote.split()))


def test_every_source_quote_sits_at_its_recorded_line():
    for quote in QUOTES:
        if quote["kind"] != "src":
            continue
        text = source_text(quote["file"])
        match = pattern(quote["quote"]).search(text)
        assert match is not None, quote["key"]
        line = text[:match.start()].count("\n") + 1
        assert line == quote["line"], (quote["key"], line, quote["line"])


def test_every_documentation_quote_is_on_the_saved_page():
    for quote in QUOTES:
        if quote["kind"] != "doc":
            continue
        assert pattern(quote["quote"]).search(page_text(quote["file"])), quote["key"]


def test_raw_quotes_are_verbatim_from_the_source_file():
    for quote in QUOTES:
        if quote["kind"] != "src":
            continue
        text = source_text(quote["file"])
        assert quote["raw"] in text, quote["key"]
        assert " ".join(quote["raw"].split()) == quote["quote"], quote["key"]


def test_the_versions_match_the_installed_packages():
    import gunicorn
    import uvicorn

    assert RECORD["versions"] == {"gunicorn": gunicorn.__version__,
                                  "uvicorn": uvicorn.__version__}
