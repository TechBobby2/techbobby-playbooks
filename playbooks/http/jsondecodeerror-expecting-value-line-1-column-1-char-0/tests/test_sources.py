"""Every quotation is present in the saved file at the lines its label prints."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
RECORD = json.loads((ROOT / "results" / "09_sources.json").read_text(encoding="utf-8"))


def norm(text: str) -> str:
    import re
    text = " ".join(text.replace("\xa0", " ").split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text


def test_all_quotes_verified():
    assert RECORD["total"] == 20
    assert RECORD["verified"] == 20
    assert RECORD["missing"] == []
    assert RECORD["docs_total"] == 9
    assert RECORD["source_total"] == 11
    for record in RECORD["quotes"] + RECORD["source_quotes"]:
        assert record["verified"], record["key"]
        assert record["must"] in record["quote"], record["key"]


def test_quotes_match_the_saved_files_again():
    for record in RECORD["quotes"] + RECORD["source_quotes"]:
        path = SOURCES / record["file"]
        lines = path.read_text(encoding="utf-8").split("\n")
        slice_text = "\n".join(lines[record["line_start"] - 1:record["line_end"]])
        assert norm(slice_text) == record["quote"], record["key"]
        assert hashlib.sha256(slice_text.encode()).hexdigest() == record["sha256"]


def test_manifest_hashes():
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 8
    for entry in manifest["files"]:
        data = (SOURCES / "clients" / entry["relative"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["relative"]


def test_downloads_recorded():
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    names = {entry["name"] for entry in downloads["files"]}
    assert {"json-docs", "httpx-api", "requests-api", "rfc8259.txt"} <= names
