"""The quotations: re-verify every saved documentation line and source line against its file."""
from __future__ import annotations

import json
import pathlib

import probe09

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"


def test_every_quotation_verifies_against_its_file():
    quotes, missing = probe09.verify_quotes(probe09.QUOTES, SOURCES)
    source_quotes, source_missing = probe09.verify_quotes(probe09.SOURCE_QUOTES, SOURCES)
    assert missing == []
    assert source_missing == []
    assert len(quotes) == 14
    assert len(source_quotes) == 24
    for record in quotes + source_quotes:
        assert record["verified"] is True, record["key"]
        assert record["lines"], record["key"]
        assert record["sha256"]


def test_recorded_quotes_equal_the_verified_files():
    recorded = json.loads((ROOT / "results" / "09_sources.json").read_text(encoding="utf-8"))
    quotes, _ = probe09.verify_quotes(probe09.QUOTES, SOURCES)
    source_quotes, _ = probe09.verify_quotes(probe09.SOURCE_QUOTES, SOURCES)
    by_key = {record["key"]: record for record in recorded["quotes"] + recorded["source_quotes"]}
    for record in quotes + source_quotes:
        assert by_key[record["key"]]["sha256"] == record["sha256"], record["key"]
        assert by_key[record["key"]]["quote"] == record["quote"], record["key"]
        assert by_key[record["key"]]["file_sha256"] == record["file_sha256"], record["key"]


def test_source_files_are_saved_under_sources_src():
    listed = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    names = {row["name"] for row in listed["source_files"]}
    assert len(names) == 13
    for name in names:
        assert (SOURCES / name).exists(), name
    for row in listed["source_files"]:
        assert row["lines"] > 50
