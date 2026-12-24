"""Every quotation is present in the saved file at the lines its label prints."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
RECORD = json.loads((ROOT / "results" / "09_sources.json").read_text(encoding="utf-8"))


def norm(text: str) -> str:
    text = " ".join(text.replace("\xa0", " ").split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text


def test_all_quotes_verified():
    assert RECORD["total"] == 34
    assert RECORD["verified"] == 34
    assert RECORD["missing"] == []
    assert RECORD["docs_total"] == 18
    assert RECORD["source_total"] == 16
    for record in RECORD["quotes"] + RECORD["source_quotes"]:
        assert record["verified"], record["key"]
        assert norm(record["must"]) in record["quote"], record["key"]


def test_busy_recovery_quote_says_another_process_is_recovering():
    record = next(row for row in RECORD["quotes"] if row["key"] == "rescode_busy_recovery")
    assert "another process is busy recovering a WAL mode database file" in record["quote"]
    assert "SQLITE_BUSY_RECOVERY (261)" in record["page"]


def test_quotes_match_the_saved_files_again():
    for record in RECORD["quotes"] + RECORD["source_quotes"]:
        path = SOURCES / record["file"]
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
        slice_text = "\n".join(lines[record["line_start"] - 1:record["line_end"]])
        assert norm(slice_text) == record["quote"], record["key"]
        assert hashlib.sha256(slice_text.encode()).hexdigest() == record["sha256"]


def test_downloads_recorded():
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    names = {entry["name"] for entry in downloads["files"]}
    assert {"rescode.txt", "wal.txt", "uri.txt", "pragma.txt", "pysqlite.txt",
            "src/sqlite_main.c", "src/sqlite_os_unix.c",
            "src/cpython_sqlite_util.c"} <= names
    for entry in downloads["files"]:
        data = (SOURCES / entry["name"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["name"]
