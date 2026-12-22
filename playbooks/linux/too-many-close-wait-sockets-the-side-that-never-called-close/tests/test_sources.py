"""The 21 quotations are still on the saved lines they name, and the copies match their sha256."""
from __future__ import annotations

import hashlib
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def load() -> dict:
    return json.loads((ROOT / "results" / "03_sources.json").read_text(encoding="utf-8"))


def test_totals():
    record = load()
    assert record["total"] == 21
    assert record["docs_total"] == 15
    assert record["source_total"] == 6
    assert record["verified"] == 21
    assert record["missing"] == []


def test_quotes_still_match_files():
    record = load()
    for entry in record["quotes"] + record["source_quotes"]:
        lines = (SOURCES / entry["file"]).read_text(encoding="utf-8").splitlines()
        slice_text = "\n".join(lines[entry["line_start"] - 1:entry["line_end"]])
        assert norm(slice_text) == entry["quote"], entry["key"]
        assert entry["verified"] is True, entry["key"]
        assert hashlib.sha256(slice_text.encode()).hexdigest() == entry["sha256"], entry["key"]


def test_manifest_matches_copies():
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 3
    for entry in manifest["files"]:
        path = SOURCES / "clients" / entry["relative"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]


def test_downloads_manifest_matches_saved_pages():
    manifest = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 6
    for entry in manifest["files"]:
        text_path = SOURCES / f"{entry['name']}.txt"
        assert hashlib.sha256(text_path.read_bytes()).hexdigest() == entry["text_sha256"]
