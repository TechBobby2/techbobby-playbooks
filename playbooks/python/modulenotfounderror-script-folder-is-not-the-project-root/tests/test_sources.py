"""The quotation records: every quote is on its saved lines and the source copies match."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"


def test_every_quote_verified():
    record = json.loads((ROOT / "results" / "07_sources.json").read_text(encoding="utf-8"))
    assert record["verified"] == record["total"] == 25
    assert record["missing"] == []
    for quote in record["quotes"] + record["source_quotes"]:
        assert quote["verified"] is True, quote["key"]
        assert quote["must"] in quote["quote"], quote["key"]
        path = SOURCES / quote["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        slice_lines = lines[quote["line_start"] - 1:quote["line_end"]]
        slice_text = " ".join("\n".join(slice_lines).split())
        if quote.get("sentences"):
            joiner = " [...] " if quote.get("ellipsis") else " "
            assert quote["quote"] == joiner.join(
                " ".join(sentence.split()) for sentence in quote["sentences"]), quote["key"]
            for sentence in quote["sentences"]:
                assert " ".join(sentence.split()) in slice_text, quote["key"]
        else:
            assert slice_text == quote["quote"], quote["key"]
        assert hashlib.sha256(("\n".join(slice_lines)).encode()).hexdigest() == quote["sha256"]


def test_source_copies_match_manifest():
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["python"] == "3.12.16"
    for entry in manifest["files"]:
        data = (SOURCES / "clients" / entry["relative"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["relative"]
        assert len(data.decode("utf-8").splitlines()) == entry["lines"]


def test_download_manifest_hashes():
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    names = {entry["name"] for entry in downloads["files"]}
    assert {"python-cmdline", "python-sys", "python-site", "pep552"} <= names
    for entry in downloads["files"]:
        html_bytes = (SOURCES / f"{entry['name']}.html").read_bytes()
        text_bytes = (SOURCES / f"{entry['name']}.txt").read_bytes()
        assert hashlib.sha256(html_bytes).hexdigest() == entry["html_sha256"]
        assert hashlib.sha256(text_bytes).hexdigest() == entry["text_sha256"]


def test_quote_texts_are_the_expected_passages():
    record = json.loads((ROOT / "results" / "07_sources.json").read_text(encoding="utf-8"))
    quotes = {q["key"]: q["quote"] for q in record["quotes"]}
    assert "current directory will be added to the start of sys.path" in quotes["cmd_m_cwd"]
    assert "resolve symbolic links" in quotes["sys_path_prepend"]
    assert "directory containing the symlink is not added" in quotes["tut_symlink"]
    assert "alphabetically before" in quotes["site_alphabetical"]
    assert "lowest bit of the bit field" in quotes["pep552_header"]
    source = {q["key"]: q["quote"] for q in record["source_quotes"]}
    assert "source_mtime = int(st['mtime'])" in source["src_ts_mtime_int"]
    assert "bytecode is stale" in source["src_ts_validate"]
    assert "check_source = flags & 0b10 != 0" in source["src_hash_flags"]
