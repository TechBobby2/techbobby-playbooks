"""Every quotation in the playbook exists in the saved page or source window."""
from __future__ import annotations

import json
import pathlib
import re

import probe05

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
SOURCES = ROOT / "sources"


def docs_found():
    quotes, missing = [], []
    for key, page, name, must in probe05.DOCS:
        shown = probe05.tidy_doc(re.sub(r"\s+", " ", must))
        found = shown in probe05.clean_text(name)
        quotes.append({"key": key, "page": page, "file": name, "must": must, "found": found})
        if not found:
            missing.append(key)
    return quotes, missing


def sources_found():
    quotes, missing = [], []
    for key, page, name, start, end, must in probe05.SOURCE_QUOTES:
        lines = (SOURCES / "src" / name).read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start - 1:end]
        found = must in "\n".join(chunk)
        quotes.append({"key": key, "page": page, "file": name, "start": start, "end": end,
                       "must": must, "found": found})
        if not found:
            missing.append(key)
    return quotes, missing


def test_docs_and_source_quotes_verify():
    quotes, missing_docs = docs_found()
    source_quotes, missing_source = sources_found()
    assert missing_docs == []
    assert missing_source == []
    assert len(quotes) == 11 and len(source_quotes) == 15
    assert all(record["found"] for record in quotes + source_quotes)


def test_source_quotes_are_inside_their_declared_line_range():
    for key, page, name, start, end, must in probe05.SOURCE_QUOTES:
        lines = (SOURCES / "src" / name).read_text(encoding="utf-8", errors="replace").splitlines()
        window = lines[start - 1:end]
        assert window and end >= start, key
        assert must in "\n".join(window), key


def test_sources_record_matches_the_saved_files():
    record = json.loads((RESULTS / "05_sources.json").read_text(encoding="utf-8"))
    assert record["total"] == 26 and record["verified"] == 26
    assert record["docs_total"] == 11 and record["source_total"] == 15
    assert record["missing"] == []
    for row in record["quotes"]:
        assert row["found"] is True, row["key"]
        assert row["file"] in {entry[2] for entry in probe05.DOCS}, row["key"]
    for row in record["source_quotes"]:
        assert row["found"] is True, row["key"]
        lines = (SOURCES / "src" / row["file"]).read_text(encoding="utf-8",
                                                           errors="replace").splitlines()
        assert row["lines"] == lines[row["start"] - 1:row["end"]], row["key"]
    assert record["total"] == record["docs_total"] + record["source_total"]


def test_named_quotes_sit_in_the_saved_text():
    keys = {row[0]: row for row in probe05.SOURCE_QUOTES}
    path_text = probe05.clean_text("library_os_path.html")
    assert "including broken symbolic links" in path_text
    assert "Returns False for broken symbolic links." in path_text
    unix_text = probe05.clean_text("using_unix.html")
    assert "A good choice is usually #!/usr/bin/env python3" in unix_text
    record = keys["exceptions_errnomap"]
    lines = (SOURCES / "src" / record[2]).read_text(encoding="utf-8").splitlines()
    assert "ADD_ERRNO(FileNotFoundError, ENOENT);" in "\n".join(
        lines[record[3] - 1:record[4]])
    record = keys["binfmt_script"]
    lines = (SOURCES / "src" / record[2]).read_text(encoding="utf-8").splitlines()
    assert "file = open_exec(i_name);" in "\n".join(lines[record[3] - 1:record[4]])
    record = keys["subprocess_audit"]
    lines = (SOURCES / "src" / record[2]).read_text(encoding="utf-8").splitlines()
    assert 'sys.audit("subprocess.Popen", executable, args, cwd, env)' in "\n".join(
        lines[record[3] - 1:record[4]])
