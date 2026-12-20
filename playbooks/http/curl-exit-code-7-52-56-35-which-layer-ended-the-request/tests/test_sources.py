"""The quotation record against the saved curl manual."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SOURCES = json.loads((HERE / "results" / "03_sources.json").read_text(encoding="utf-8"))
MANUAL = HERE / "sources" / "curl-manual.txt"


def test_each_quote_is_in_the_manual_at_the_recorded_lines():
    lines = MANUAL.read_text(encoding="utf-8").splitlines()
    for record in SOURCES["quotes"]:
        chunk = " ".join(" ".join(lines[record["line_start"] - 1:record["line_end"]]).split())
        assert record["quote"] in chunk, record["key"]


def test_the_manual_hash_matches_the_shipped_file():
    assert hashlib.sha256(MANUAL.read_bytes()).hexdigest() == SOURCES["sha256"]
    assert MANUAL.stat().st_size == SOURCES["bytes"]


def test_the_four_headline_wording_quotes_are_there():
    quotes = {record["key"]: record["quote"] for record in SOURCES["quotes"]}
    assert quotes["exit_7"] == "Failed to connect to host."
    assert quotes["exit_35"] == "SSL connect error. The SSL handshaking failed."
    assert quotes["exit_52"].startswith("The server did not reply anything")
    assert quotes["exit_56"] == "Failure in receiving network data."
    assert "Transient error means either" in quotes["retry_transient"]
