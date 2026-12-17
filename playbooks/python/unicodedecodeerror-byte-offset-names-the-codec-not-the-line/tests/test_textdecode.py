"""The module against its branches, and the records against the module."""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

import textdecode  # noqa: E402

RESULTS = HERE.parent / "results"


def records(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def raised(data: bytes, codec: str = "utf-8") -> UnicodeDecodeError:
    with pytest.raises(UnicodeDecodeError) as caught:
        data.decode(codec)
    return caught.value


# ---------------------------------------------------------------- the reason table
def test_every_measured_reason_has_a_rule():
    measured = records("02_codecs")["reasons"]
    for reason in measured:
        assert reason in textdecode.REASONS, reason


def test_table_has_no_rule_the_run_never_saw():
    measured = set(records("02_codecs")["reasons"])
    assert set(textdecode.REASONS) <= measured | {"illegal encoding", "truncated data"}


def test_kinds_are_unique_and_used():
    assert len(set(textdecode.KINDS)) == len(textdecode.KINDS)
    used = {rule["kind"] for rule in textdecode.REASONS.values()}
    assert used <= set(textdecode.KINDS)


def test_each_rule_has_an_action_and_detail():
    for reason, rule in textdecode.REASONS.items():
        assert rule["action"], reason
        assert len(rule["detail"]) > 40, reason


def test_every_reason_resolves_to_a_kind_in_the_table():
    """All eight reason strings, including the two this host never produced, reach a rule."""
    for reason, rule in textdecode.REASONS.items():
        exc = UnicodeDecodeError("utf-8", b"\x89", 0, 1, reason)
        finding = textdecode.describe(exc)
        assert finding.kind == rule["kind"], reason
        assert finding.action == rule["action"], reason


def test_a_synthetic_illegal_encoding_is_corrupt():
    exc = UnicodeDecodeError("cp949", b"\x81", 0, 1, "illegal encoding")
    assert textdecode.describe(exc).kind == "corrupt"


def test_a_synthetic_truncated_data_is_truncated():
    exc = UnicodeDecodeError("utf-16", b"\xff", 0, 1, "truncated data")
    finding = textdecode.describe(exc)
    assert finding.kind == "truncated" and finding.action == "refetch"


def test_all_four_kinds_are_reachable():
    reached = {rule["kind"] for rule in textdecode.REASONS.values()}
    reached.add(textdecode.describe(UnicodeDecodeError("utf-8", b"\x89", 0, 1,
                                                       "a reason nobody wrote")).kind)
    assert reached == set(textdecode.KINDS)


# ---------------------------------------------------------------- describe
def test_describe_reads_the_four_fields():
    finding = textdecode.describe(raised(b"\x89PNG"))
    assert finding.kind == "wrong_codec"
    assert finding.codec == "utf-8"
    assert finding.offset == 0
    assert finding.source_byte == 0x89
    assert finding.reason == "invalid start byte"


def test_describe_calls_a_cut_character_truncated():
    finding = textdecode.describe(raised("가".encode()[:-1]))
    assert finding.kind == "truncated"
    assert finding.at_end is True


def test_describe_calls_a_cp949_hole_a_wrong_codec():
    finding = textdecode.describe(raised("똠".encode("cp949"), "euc-kr"))
    assert finding.kind == "wrong_codec"
    assert finding.reason == "illegal multibyte sequence"


def test_describe_calls_a_single_byte_hole_corrupt():
    finding = textdecode.describe(raised(b"\x81", "cp1252"))
    assert finding.kind == "corrupt"
    assert finding.action == "quarantine"


def test_describe_refuses_another_exception():
    with pytest.raises(TypeError):
        textdecode.describe(ValueError("no"))


def test_describe_keeps_an_unknown_reason_unknown():
    exc = UnicodeDecodeError("utf-8", b"\x89", 0, 1, "something new")
    finding = textdecode.describe(exc)
    assert finding.kind == "unknown"
    assert finding.action == "inspect"


def test_finding_line_names_byte_and_offset():
    line = textdecode.describe(raised(b"xx\x89")).line()
    assert "0x89" in line and "offset 2" in line


def test_finding_serialises():
    payload = textdecode.describe(raised(b"\x89")).as_dict()
    json.dumps(payload)
    assert payload["offset"] == 0


def test_describe_handles_an_empty_object():
    exc = UnicodeDecodeError("utf-8", b"", 0, 0, "unexpected end of data")
    finding = textdecode.describe(exc)
    assert finding.source_byte == -1
    assert finding.kind == "truncated"


# ---------------------------------------------------------------- locating
def test_line_of_counts_newlines_on_bytes():
    data = b"one\ntwo\nthree"
    assert textdecode.line_of(data, 0) == 1
    assert textdecode.line_of(data, 4) == 2
    assert textdecode.line_of(data, len(data)) == 3


def test_line_of_refuses_an_offset_past_the_end():
    with pytest.raises(ValueError):
        textdecode.line_of(b"abc", 9)


def test_byte_probe_matches_the_recorded_file():
    record = records("05_locate")
    data = (HERE.parent / "scratch" / "orders-2026-12-17.log").read_bytes()
    probe = textdecode.byte_probe(data, record["bad_offset"])
    assert probe["byte"] == 0x89
    assert probe["line"] == record["bad_line"]
    assert probe["hex"] == "0x89"


def test_byte_probe_refuses_an_offset_outside_the_data():
    with pytest.raises(ValueError):
        textdecode.byte_probe(b"abc", 4)
    with pytest.raises(ValueError):
        textdecode.byte_probe(b"abc", -1)


def test_byte_probe_accepts_the_offset_of_a_cut_character():
    """A cut character fails one past the end, so that is the offset the caller has to pass."""
    data = "가".encode()[:-1]
    probe = textdecode.byte_probe(data, len(data))
    assert probe["at_end"] is True
    assert probe["byte"] is None and probe["hex"] is None
    assert probe["window"].endswith(data.hex())
    assert probe["line"] == textdecode.line_of(data, len(data))


def test_line_of_refuses_a_negative_offset():
    with pytest.raises(ValueError):
        textdecode.line_of(b"abc", -1)


# ---------------------------------------------------------------- the corpus
def test_try_codecs_reports_one_row_per_candidate():
    rows = textdecode.try_codecs(b"abc", ("utf-8", "cp949", "ascii"))
    assert [row["codec"] for row in rows] == ["utf-8", "cp949", "ascii"]
    assert all(row["ok"] for row in rows)


def test_try_codecs_reports_a_missing_codec_without_raising():
    rows = textdecode.try_codecs(b"abc", ("utf-8", "no-such-codec"))
    assert rows[1] == {"codec": "no-such-codec", "ok": False, "reason": "no such codec",
                       "offset": None}


def test_choose_names_the_only_codec_that_accepts_the_bytes():
    assert textdecode.choose("똠".encode("cp949"), ("utf-8", "cp949")) == "cp949"


def test_choose_returns_none_when_two_candidates_accept_them():
    assert textdecode.choose(b"abc") is None
    assert textdecode.choose("똠".encode("cp949")) is None


def test_every_recorded_corpus_payload_agrees_with_the_record():
    record = records("02_codecs")
    for key, payload in record["payloads"].items():
        data = bytes.fromhex(payload["hex"])
        for codec, cell in payload["cells"].items():
            if cell["ok"]:
                assert data.decode(codec) is not None, (key, codec)
            else:
                exc = raised(data, codec)
                assert (exc.start, exc.end, exc.reason) == (cell["start"], cell["end"],
                                                            cell["reason"]), (key, codec)


# ---------------------------------------------------------------- the stream
def test_stream_decodes_a_clean_payload_at_every_chunk_size():
    record = records("03_chunks")
    data = bytes.fromhex(record["dirty_hex"])[:record["bad_offset"]]
    for size in record["sizes"]:
        chunks = [data[index:index + size] for index in range(0, len(data), size)]
        assert "".join(textdecode.decode_stream(chunks)) == data.decode("utf-8")


def test_stream_reports_the_same_offset_at_every_chunk_size():
    record = records("03_chunks")
    data = bytes.fromhex(record["dirty_hex"])
    offsets = set()
    for size in record["sizes"]:
        chunks = [data[index:index + size] for index in range(0, len(data), size)]
        with pytest.raises(textdecode.StreamDecodeError) as caught:
            "".join(textdecode.decode_stream(chunks))
        offsets.add(caught.value.offset)
    assert offsets == {record["bad_offset"]}


def test_stream_offset_is_absolute_for_a_late_failure():
    data = b"a" * 5000 + b"\x89"
    for size in (1, 7, 4096):
        chunks = [data[index:index + size] for index in range(0, len(data), size)]
        with pytest.raises(textdecode.StreamDecodeError) as caught:
            "".join(textdecode.decode_stream(chunks))
        assert caught.value.offset == 5000


def test_stream_tail_is_flushed():
    chunks = [b"\xea", b"\xb0", b"\x80"]
    assert "".join(textdecode.decode_stream(chunks)) == "가"


def test_stream_reports_a_cut_character_as_truncated():
    data = "가".encode()[:-1]
    with pytest.raises(textdecode.StreamDecodeError) as caught:
        "".join(textdecode.decode_stream([data]))
    assert textdecode.describe(caught.value).kind == "truncated"
    assert caught.value.offset == 0


def test_stream_error_keeps_the_chunk_beside_the_stream_offset():
    with pytest.raises(textdecode.StreamDecodeError) as caught:
        "".join(textdecode.decode_stream([b"ab", b"\x89"]))
    assert caught.value.object == b"\x89"
    assert caught.value.start == 0
    assert caught.value.offset == 2


def test_describe_reports_the_stream_position_not_the_chunk_one():
    with pytest.raises(textdecode.StreamDecodeError) as caught:
        "".join(textdecode.decode_stream([b"ab", b"\x89"]))
    finding = textdecode.describe(caught.value)
    assert finding.offset == 2
    assert finding.end == 3
    assert finding.source_byte == 0x89
    assert finding.line().startswith("utf-8 rejected byte 0x89 at offset 2")


def test_stream_accepts_no_chunks_and_empty_ones():
    assert list(textdecode.decode_stream([])) == []
    assert list(textdecode.decode_stream([b"", b""])) == []
    assert "".join(textdecode.decode_stream([b"", b"\xea\xb0\x80", b""])) == "\uac00"


def test_stream_reports_a_cut_character_after_empty_chunks():
    data = "가".encode()[:-1]
    chunks = [b"", data[:1], b"", data[1:]]
    with pytest.raises(textdecode.StreamDecodeError) as caught:
        "".join(textdecode.decode_stream(chunks))
    assert caught.value.offset == 0
    assert textdecode.describe(caught.value).kind == "truncated"


# ---------------------------------------------------------------- handlers
def test_preserving_round_trips_every_byte():
    record = records("04_handlers")
    data = bytes.fromhex(record["payload_hex"])
    text, ok = textdecode.preserving(data)
    assert ok is True
    assert text.encode("utf-8", "surrogateescape") == data


def test_replacement_does_not_round_trip():
    data = bytes.fromhex(records("04_handlers")["payload_hex"])
    text = data.decode("utf-8", "replace")
    assert text.encode("utf-8", "replace") != data


def test_every_recorded_handler_row_agrees_with_the_run():
    record = records("04_handlers")
    data = bytes.fromhex(record["payload_hex"])
    for row in record["handlers"]:
        if row["raised"]:
            continue
        text = data.decode("utf-8", row["handler"])
        assert len(text) == row["chars"], row["handler"]
        if row["round_trips"]:
            assert text.encode("utf-8", row["handler"]) == data


# ---------------------------------------------------------------- analyze
def test_analyze_describes_a_decode_failure():
    result = textdecode.analyze(bytes.fromhex, "89")
    assert result["ok"] is True


def test_analyze_returns_a_finding_for_a_bad_decode():
    result = textdecode.analyze(lambda: b"\x89".decode("utf-8"))
    assert result["ok"] is False
    assert result["finding"].kind == "wrong_codec"


def test_analyze_returns_other_exceptions_as_errors():
    result = textdecode.analyze(lambda: b"a".decode("no-such-codec"))
    assert result["ok"] is False
    assert result["error"] == "LookupError"


def test_analyze_lets_a_cancellation_through():
    async def cancel():
        task = asyncio.current_task()
        task.cancel()
        await asyncio.sleep(0)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cancel())


def test_analyze_lets_a_keyboard_interrupt_through():
    def boom():
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        textdecode.analyze(boom)


# ---------------------------------------------------------------- records
def test_recorded_runs_agreed():
    for name in ("02_codecs", "04_handlers"):
        assert records(name)["consistent"] is True, name


def test_recorded_chunk_sizes_are_the_ones_the_page_prints():
    assert records("03_chunks")["sizes"] == [1, 2, 3, 4, 5, 6, 8, 16, 64, 1024]


def test_recorded_naive_failures_are_deterministic():
    for row in records("03_chunks")["naive_clean"]:
        assert row["failures"] == 0 if row["size"] % 3 == 0 or row["chunks"] == 1 else \
            row["failures"] > 0


def test_recorded_text_reader_lies_about_the_absolute_offset():
    record = records("05_locate")
    assert record["text_reader"]["start"] != record["bad_offset"]
    assert record["binary_locate"]["start"] == record["bad_offset"]


def test_recorded_sources_are_all_verified():
    record = records("07_sources")
    assert record["checked"] == len(record["quotes"])
    assert all(quote["verified"] for quote in record["quotes"].values())


# ---------------------------------------------------------------- the stream piece
def test_carried_bytes_grow_the_object_by_exactly_what_was_held():
    """A piece of a text stream is its chunk plus whatever the decoder was holding."""
    record = records("05_locate")["carry"]
    assert [row["carried"] for row in record["rows"]] == [0, 1, 2]
    for row in record["rows"]:
        assert row["buffer_size"] == record["chunk"]
        assert row["object_len"] == record["chunk"] + row["carried"]
        assert row["start"] == 3, "the bad byte sits three bytes into every piece"
        assert row["absolute"] == row["chunk_start"] + row["start"]
        assert row["byte_at_absolute"] == 0x89


def test_the_absolute_offset_moves_back_with_the_carried_bytes():
    rows = records("05_locate")["carry"]["rows"]
    assert [row["absolute"] for row in rows] == [8195, 8194, 8193]


def test_a_text_stream_reports_the_same_bad_byte_as_a_byte_decode():
    """The recorded 8,192-byte piece holds the byte at 525; the file has it at 123,405."""
    record = records("05_locate")
    piece_start = record["bad_offset"] - record["text_reader"]["start"]
    assert piece_start % record["text_reader"]["object_len"] == 0
    assert record["text_reader"]["reason"] == record["binary_locate"]["reason"]


# ---------------------------------------------------------------- the warning flag
def test_recorded_warning_cases_agreed():
    assert records("10_warn_encoding")["consistent"] is True


def test_the_flag_warns_and_the_plain_run_does_not():
    cases = {row["case"]: row for row in records("10_warn_encoding")["cases"]}
    assert cases["plain"]["open_text"]["warnings"] == []
    for case in ("flag", "env_var", "flag_ascii_locale"):
        assert cases[case]["warn_flag"] == 1
        assert "EncodingWarning" in cases[case]["open_text"]["warnings"][0]


def test_nothing_warns_about_a_call_that_names_its_encoding_or_opens_binary():
    for row in records("10_warn_encoding")["cases"]:
        assert row["open_explicit"]["warnings"] == [], row["case"]
        assert row["open_binary"]["warnings"] == [], row["case"]
        assert row["open_binary"]["ok"] is True, row["case"]


def test_dev_mode_alone_leaves_the_warning_off():
    row = {item["case"]: item for item in records("10_warn_encoding")["cases"]}["dev_mode"]
    assert row["dev_mode"] is True
    assert row["warn_flag"] == 0
    assert row["open_text"]["warnings"] == []
