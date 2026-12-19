"""The quotation record: every quote has a file, a line (or a documentation URL) and its text."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SOURCES = json.loads((HERE / "results" / "04_sources.json").read_text(encoding="utf-8"))
QUOTES = SOURCES["quotes"]
BY_KEY = {quote["key"]: quote for quote in QUOTES}

EXPECTED_SRC_KEYS = {
    "checkdeadlock_comment", "set_timer", "delay_check", "flexibility",
    "errcode_40p01", "errcode_40001", "errcode_55p03", "errcode_25p02", "errcode_57014",
}
EXPECTED_DOC_KEYS = {
    "deadlocks_intro", "deadlocks_predict", "deadlocks_row", "deadlocks_order",
    "deadlocks_retry", "deadlocks_wait", "advisory_tx", "sp_lock_release", "dt_what",
    "dt_cost", "dt_exceed", "dt_log", "dt_super", "lt_abort", "lt_each", "lt_zero",
    "llw_what", "llw_default_19", "nowait_what", "skip_what", "pglocks_what",
}
DOCS_19 = {"llw_default_19"}


def collapsed(raw: str) -> str:
    raw = re.sub(r"<script.*?</script>", " ", raw, flags=re.S | re.I)
    raw = re.sub(r"<style.*?</style>", " ", raw, flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    text = " ".join(text.split())
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


def test_quote_keys_are_the_expected_set():
    assert {q["key"] for q in QUOTES if q["kind"] == "src"} == EXPECTED_SRC_KEYS
    assert {q["key"] for q in QUOTES if q["kind"] == "doc"} == EXPECTED_DOC_KEYS
    assert SOURCES["tag"] == "REL_16_2" and SOURCES["server_version_tested"] == "16.2"
    assert SOURCES["verified"] == SOURCES["total"] == 30


def test_source_quotes_have_line_numbers_and_text():
    for key in EXPECTED_SRC_KEYS:
        record = BY_KEY[key]
        assert isinstance(record["line"], int) and record["line"] > 0, key
        assert record["quote"].strip() and record["file"], key
        assert record["found"] is True, key


def test_documentation_quotes_have_urls():
    for key in EXPECTED_DOC_KEYS:
        record = BY_KEY[key]
        expected = ("https://www.postgresql.org/docs/19/" if key in DOCS_19
                    else "https://www.postgresql.org/docs/16/")
        assert record["url"].startswith(expected), key
        assert record["quote"].strip() and record["found"] is True, key


def test_the_version_note_quote_is_the_postgresql_19_default():
    assert BY_KEY["llw_default_19"]["url"] == (
        "https://www.postgresql.org/docs/19/runtime-config-logging.html")
    assert "The default is on." in BY_KEY["llw_default_19"]["quote"]
    assert "savepoint is rolled back to." in BY_KEY["sp_lock_release"]["quote"]


def test_the_error_codes_name_the_five_sqlstates():
    assert "40P01" in BY_KEY["errcode_40p01"]["quote"]
    assert "ERRCODE_T_R_DEADLOCK_DETECTED" in BY_KEY["errcode_40p01"]["quote"]
    assert "40001" in BY_KEY["errcode_40001"]["quote"]
    assert "ERRCODE_T_R_SERIALIZATION_FAILURE" in BY_KEY["errcode_40001"]["quote"]
    assert "55P03" in BY_KEY["errcode_55p03"]["quote"]
    assert "25P02" in BY_KEY["errcode_25p02"]["quote"]
    assert "57014" in BY_KEY["errcode_57014"]["quote"]


def test_the_source_comments_say_the_timer_and_the_victim_choice():
    assert "DEADLOCK_TIMEOUT fired" in BY_KEY["checkdeadlock_comment"]["quote"]
    assert "Set timer" in BY_KEY["set_timer"]["quote"]
    assert "kill some other transaction" in BY_KEY["flexibility"]["quote"]


def test_saved_files_still_contain_their_quotes():
    sources = HERE / "sources"
    if not sources.exists():
        return
    for record in QUOTES:
        path = sources / record["file"]
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8", errors="replace")
        if record["kind"] == "src":
            assert raw.count(record["quote"]) == 1, record["key"]
            assert raw[:raw.index(record["quote"])].count("\n") + 1 == record["line"], record["key"]
        else:
            assert record["quote"] in collapsed(raw), record["key"]
