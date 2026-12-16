"""The quotation record: every quote has a file, a line (or a documentation URL) and its text."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SOURCES = json.loads((HERE / "results" / "08_sources.json").read_text(encoding="utf-8"))
QUOTES = SOURCES["quotes"]

EXPECTED_SOURCE_KEYS = {
    "errcodes_53300", "errcodes_25p02", "errcodes_25p03", "errcodes_55p03", "errcodes_57014",
    "errcodes_57p01", "errcodes_57p05", "postmaster_toomany", "proc_toomany", "postinit_reserved",
    "proc_have_n_free", "guc_max_connections", "guc_superuser_reserved",
    "guc_reserved_connections", "guc_idle_in_txn", "guc_idle_session",
    "postgres_57p01", "postgres_57p05",
    "asyncpg_53300", "asyncpg_acquire_timeout", "asyncpg_wait_for_doc",
}
EXPECTED_DOC_KEYS = {
    "doc_max_connections", "doc_superuser", "doc_superuser_default", "doc_reserved",
    "doc_idle_session", "doc_idle_in_txn", "doc_statement_timeout", "doc_lock_timeout",
}


def test_source_keys():
    assert set(QUOTES) == EXPECTED_SOURCE_KEYS | EXPECTED_DOC_KEYS
    assert SOURCES["tag"] == "REL_16_2"
    assert SOURCES["server_version_tested"] == "16.2"
    assert SOURCES["asyncpg"] == "0.32.0"


def test_source_quotes_have_line_numbers_and_text():
    for key in EXPECTED_SOURCE_KEYS:
        record = QUOTES[key]
        assert isinstance(record["line"], int) and record["line"] > 0, key
        assert record["quote"].strip(), key
        assert record["file"], key


def test_documentation_quotes_have_urls():
    for key in EXPECTED_DOC_KEYS:
        record = QUOTES[key]
        assert record["url"].startswith("https://www.postgresql.org/docs/16/"), key
        assert record["quote"].strip(), key
        assert record["line"] is None, key


def test_the_53300_line_is_the_erroneous_code_definition():
    line = QUOTES["errcodes_53300"]["quote"]
    assert "53300" in line and "ERRCODE_TOO_MANY_CONNECTIONS" in line
    assert QUOTES["errcodes_53300"]["file"].endswith("errcodes.txt")


def test_the_three_fatal_texts_are_quoted_verbatim():
    postinit = QUOTES["postinit_reserved"]["quote"]
    assert "remaining connection slots are reserved for roles with the %s attribute" in postinit
    assert 'remaining connection slots are reserved for roles with privileges of the \\"%s\\" role' in postinit
    assert "sorry, too many clients already" in QUOTES["proc_toomany"]["quote"]
    assert "sorry, too many clients already" in QUOTES["postmaster_toomany"]["quote"]


def test_the_asyncpg_lines_name_53300_and_the_timeout_wait():
    assert "sqlstate = '53300'" in QUOTES["asyncpg_53300"]["quote"]
    assert "compat.wait_for" in QUOTES["asyncpg_acquire_timeout"]["quote"]
    assert "raises TimeoutError" in QUOTES["asyncpg_wait_for_doc"]["quote"]


def test_saved_files_still_contain_their_quotes_when_present():
    """When the archive is unpacked with its sources/ directory, the quotes must still match."""
    sources = HERE / "sources"
    if not sources.exists():
        return
    for key in EXPECTED_SOURCE_KEYS:
        record = QUOTES[key]
        if record["file"].startswith("asyncpg/"):
            continue
        path = sources / record["file"]
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8")
        assert content.count(record["quote"]) == 1, key
        assert content[:content.index(record["quote"])].count("\n") + 1 == record["line"], key
