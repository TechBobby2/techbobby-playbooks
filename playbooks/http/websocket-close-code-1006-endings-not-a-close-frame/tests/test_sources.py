"""The quoted sources, checked against the files they were read from.

A document that cites a section and a line is only as good as the day the citation was recorded,
so these tests re-read the record and the source: an RFC quotation has to be inside the section
the record names, and a library quotation has to still be at the line the record prints.
"""
from __future__ import annotations

import json
import pathlib
import re

import aiohttp

HERE = pathlib.Path(__file__).resolve().parent.parent
RFC = HERE / "sources" / "rfc6455.txt"
SOURCES = json.loads((HERE / "results" / "06_sources.json").read_text(encoding="utf-8"))
MASK = json.loads((HERE / "results" / "07_maskreader.json").read_text(encoding="utf-8"))
SITE = pathlib.Path(aiohttp.__file__).resolve().parent.parent
HEADER = re.compile(r"^(\d+(?:\.\d+)*)\.\s{2,}(\S.*)$")


def norm(text: str) -> str:
    return " ".join(text.split())


def sections(lines: list[str]) -> dict[str, tuple[int, int]]:
    starts = []
    for number, text in enumerate(lines, start=1):
        match = HEADER.match(text)
        if match and " . . ." not in text:
            starts.append((match.group(1), number))
    return {name: (start, starts[index + 1][1] - 1 if index + 1 < len(starts) else len(lines))
            for index, (name, start) in enumerate(starts)}


def test_every_rfc_quotation_is_inside_the_section_the_page_names():
    lines = RFC.read_text(encoding="utf-8").split("\n")
    bounds = sections(lines)
    flat = norm("\n".join(lines))
    checked = 0
    for key, record in SOURCES["quotes"].items():
        if record["file"] != "rfc6455.txt":
            continue
        checked += 1
        quoted = norm(record["quote"])
        assert quoted in flat, key
        start, end = bounds[record["section"]]
        assert start <= record["line"] <= record["line_end"] <= end, (
            f"{key} cites {record['line']}-{record['line_end']} but section "
            f"{record['section']} is lines {start}-{end}")
        first, last = record["section_lines"].split("-")
        assert (int(first), int(last)) == (start, end), key
    assert checked >= 10


def test_the_section_check_is_recorded_for_every_rfc_quotation():
    assert set(SOURCES["section_check"]) == {
        key for key, record in SOURCES["quotes"].items() if record["file"] == "rfc6455.txt"}
    assert all(SOURCES["section_check"].values())


def test_every_library_quotation_is_still_at_the_recorded_line():
    for key, record in SOURCES["quotes"].items():
        if record["file"] == "rfc6455.txt":
            continue
        path = SITE / record["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        wanted = record["quote"].splitlines()
        start = record["line"] - 1
        assert lines[start:start + len(wanted)] == wanted, f"{key} moved in {record['file']}"


def test_both_aiohttp_readers_were_measured_and_agreed():
    default = MASK["readers"]["default"]
    python_reader = MASK["readers"]["python_reader"]
    assert default["reader"].endswith("reader_c.WebSocketReader")
    assert python_reader["reader"].endswith("reader_py.WebSocketReader")
    assert default["code"] == python_reader["code"] == 1000
    assert default["messages"] == python_reader["messages"] == 1
    assert MASK["both_accept"] is True


def test_the_reader_has_no_notion_of_its_side():
    assert MASK["reader_py"]["side_words"]["server"] == 0
    assert MASK["reader_py"]["side_words"]["side"] == 0
    assert "side" not in MASK["reader_py"]["init_parameters"]
    for name in ("mask_bit", "mask_state", "mask_key", "unmask"):
        assert MASK["reader_py"][name], name
