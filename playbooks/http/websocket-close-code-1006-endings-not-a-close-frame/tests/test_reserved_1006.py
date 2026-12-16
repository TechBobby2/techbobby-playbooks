"""The forbidden close code, checked against its record and against the two libraries' rules.

The article says websockets refuses a close frame carrying 1006 and aiohttp accepts it. Each of
those sentences is a claim about a record in results/, so each is asserted here, together with
the two allow-lists the record counts, in case a library upgrade moves one of them.
"""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "sandbox"))

import closecodes  # noqa: E402 - after sandbox/ is on the path

RECORD = json.loads((HERE / "results" / "08_reserved_1006.json").read_text(encoding="utf-8"))


def cell(client: str) -> dict:
    return RECORD["cells"][client]["summary"]


def test_every_cell_is_stable_across_its_runs() -> None:
    assert RECORD["cells"], "the record has no cells"
    for client, row in RECORD["cells"].items():
        assert row["stable"], f"{client} answered differently across its runs"
        first = {key: value for key, value in row["runs"][0].items() if key != "seconds"}
        for later in row["runs"][1:]:
            assert {key: value for key, value in later.items() if key != "seconds"} == first


def test_websockets_refuses_the_frame_and_says_so() -> None:
    for client in ("ws_async", "ws_sync"):
        summary = cell(client)
        assert summary["outcome"] == "raised"
        assert summary["code"] == 1006, "websockets reported something other than 1006"
        assert summary["sent_code"] == 1002, "websockets did not answer with a protocol error"
        assert summary["client_close"] == 1002
        assert summary["exc"] == ["ConnectionClosedError", "ProtocolError"]
        assert "invalid status code" in summary["message"]
        assert closecodes.classify(summary).kind == closecodes.PEER_FRAME_REJECTED


def test_aiohttp_reads_the_code_and_reports_no_error() -> None:
    summary = cell("aiohttp")
    assert summary["outcome"] == "closed", "aiohttp raised where the record says it did not"
    assert summary["code"] == 1006, "aiohttp did not report the code it read"
    assert summary["sent_code"] is None, "aiohttp sent a close code of its own"
    assert summary["exc"] == []
    assert summary["messages"] == 1
    # The trap the record names: the module cannot tell this ending from a lost transport.
    assert closecodes.classify(summary).kind == closecodes.NO_CLOSE_FRAME


def test_the_two_allow_lists_are_what_the_page_says() -> None:
    rules = RECORD["rules"]
    assert rules["aiohttp"]["has_1006"] is True
    assert rules["aiohttp"]["has_1005"] is False
    assert rules["websockets"]["has_1006"] is False
    import aiohttp
    from websockets import frames
    assert len({int(code) for code in aiohttp.WSCloseCode}) == rules["aiohttp"]["codes"]
    assert len({int(code) for code in frames.EXTERNAL_CLOSE_CODES}) == rules["websockets"]["codes"]
    assert 1006 in {int(code) for code in aiohttp.WSCloseCode}
    assert 1006 not in {int(code) for code in frames.EXTERNAL_CLOSE_CODES}


def test_websockets_will_not_serialize_the_frame() -> None:
    from websockets.exceptions import ProtocolError
    from websockets.frames import Close
    assert RECORD["send_side"]["raised"] == "ProtocolError"
    with pytest.raises(ProtocolError):
        Close(1006, "reserved").serialize()
