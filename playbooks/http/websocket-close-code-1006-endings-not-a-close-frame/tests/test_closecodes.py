"""The verdict module, checked against every recorded cell rather than against its own claims."""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "sandbox"))

import closecodes  # noqa: E402 - after sandbox/ is on the path

MATRIX = json.loads((HERE / "results" / "03_matrix.json").read_text(encoding="utf-8"))
PROXY = json.loads((HERE / "results" / "05_proxy.json").read_text(encoding="utf-8"))
POLICY = json.loads((HERE / "results" / "04_policy.json").read_text(encoding="utf-8"))

#: What each ending must be read as. websockets and aiohttp are given separately on purpose:
#: where they differ, the difference is the measurement.
EXPECTED = {
    "normal": ("clean", "clean"),
    "gone": ("going_away", "going_away"),
    "internal": ("peer_error", "peer_error"),
    "restart": ("going_away", "going_away"),
    "too_big": ("too_big", "too_big"),
    "fin_no_close": ("no_close_frame", "no_close_frame"),
    "rst_no_close": ("no_close_frame", "no_close_frame"),
    "truncated": ("no_close_frame", "no_close_frame"),
    "close_then_rst": ("clean", "clean"),
    "bad_reason_utf8": ("peer_frame_rejected", "invalid_payload"),
    "close_1005": ("peer_frame_rejected", "protocol"),
    "close_one_byte": ("peer_frame_rejected", "protocol"),
    "masked": ("peer_frame_rejected", "clean"),
    "text_bad_utf8": ("clean", "invalid_payload"),
    "reject403": ("handshake_rejected", "handshake_rejected"),
    "reject400": ("handshake_rejected", "handshake_rejected"),
    "stall": ("open_timeout", "open_timeout"),
    "ping_timeout": ("keepalive_lost", "keepalive_lost"),
}


def observation(scenario: str, client: str) -> dict:
    cell = MATRIX["cells"][f"{scenario}|{client}"]
    row = dict(cell["summary"])
    if cell["runs"][0].get("status") is not None:
        row["status"] = cell["runs"][0]["status"]
    return row


@pytest.mark.parametrize("scenario", sorted(EXPECTED))
@pytest.mark.parametrize("index,client", [(0, "ws_async"), (1, "aiohttp")])
def test_recorded_kind(scenario, index, client):
    verdict = closecodes.classify(observation(scenario, client))
    assert verdict.kind == EXPECTED[scenario][index]


def test_every_cell_is_covered():
    assert set(EXPECTED) == set(MATRIX["scenarios"])
    for scenario in MATRIX["scenarios"]:
        for client in ("ws_async", "ws_sync", "aiohttp"):
            assert closecodes.classify(observation(scenario, client)).kind in {
                kind for pair in EXPECTED.values() for kind in pair}


def test_the_two_websockets_clients_agree():
    for scenario in MATRIX["scenarios"]:
        left = closecodes.classify(observation(scenario, "ws_async"))
        right = closecodes.classify(observation(scenario, "ws_sync"))
        assert (left.kind, left.sent, left.reconnect) == (right.kind, right.sent, right.reconnect)


def test_abnormal_delivery_is_unknown_unless_the_frame_was_refused():
    for scenario in MATRIX["scenarios"]:
        for client in ("ws_async", "aiohttp"):
            verdict = closecodes.classify(observation(scenario, client))
            if verdict.code != 1006:
                continue
            if verdict.kind == closecodes.PEER_FRAME_REJECTED:
                assert verdict.delivery == closecodes.SETTLED
                assert verdict.reconnect is False
            else:
                assert verdict.delivery == closecodes.UNKNOWN_DELIVERY


def test_a_close_frame_that_is_read_is_never_a_transport_problem():
    for scenario in MATRIX["scenarios"]:
        for client in ("ws_async", "aiohttp"):
            verdict = closecodes.classify(observation(scenario, client))
            if verdict.code in (1000, 1001, 1002, 1007, 1009, 1011, 1012):
                assert verdict.read is True
                assert verdict.delivery == closecodes.SETTLED


def test_the_proxy_cut_is_a_lost_transport():
    for key, cell in PROXY["cells"].items():
        verdict = closecodes.classify(cell["summary"])
        if key.startswith("idle"):
            assert verdict.kind == closecodes.NO_CLOSE_FRAME
            assert verdict.delivery == closecodes.UNKNOWN_DELIVERY
            assert verdict.reconnect is True
        else:
            # The keepalive kept the proxied connection alive until the origin closed it.
            assert verdict.kind == closecodes.CLEAN
            assert verdict.delivery == closecodes.SETTLED


def test_library_policy_ends_at_1009():
    for client in MATRIX["clients"]:
        row = dict(POLICY["oversize"][client])
        row["message"] = row.get("message") or ""
        assert closecodes.classify(row).kind == closecodes.TOO_BIG


def test_keepalive_without_a_sent_code_is_read_from_the_message():
    verdict = closecodes.classify({"code": 1006, "sent_code": None, "exc": [],
                                   "message": "ServerTimeoutError: No PONG received after 0.15 "
                                              "seconds"})
    assert verdict.kind == closecodes.KEEPALIVE_LOST


def test_reserved_codes_are_not_sendable_kinds():
    for code in range(1000, 1016):
        verdict = closecodes.classify({"code": code, "sent_code": None, "exc": []})
        assert verdict.kind != closecodes.ABNORMAL or code == 1006


def test_application_codes_are_not_retried_blindly():
    verdict = closecodes.classify({"code": 4001, "sent_code": None, "exc": []})
    assert verdict.kind == closecodes.APPLICATION
    assert verdict.reconnect is False


def test_handshake_status_decides_the_retry():
    for status, expected in ((403, False), (404, False), (429, True), (502, True)):
        verdict = closecodes.classify({"exc": ["InvalidStatus"], "status": status,
                                       "message": f"server rejected WebSocket connection: HTTP "
                                                  f"{status}"})
        assert verdict.kind == closecodes.HANDSHAKE
        assert verdict.reconnect is expected


def test_a_cancelled_task_is_not_a_verdict():
    def cancelled():
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        closecodes.guarded(cancelled)


def test_guarded_reads_a_plain_exception():
    def broken():
        raise ValueError("no code at all")

    verdict = closecodes.guarded(broken)
    assert verdict.kind == closecodes.UNKNOWN


def test_describe_names_the_two_codes_when_they_differ():
    verdict = closecodes.classify({"code": 1006, "sent_code": 1007, "exc": [],
                                   "message": "sent 1007; no close frame received"})
    line = closecodes.describe(verdict)
    assert "code=1006" in line and "sent=1007" in line and "reconnect=no" in line
