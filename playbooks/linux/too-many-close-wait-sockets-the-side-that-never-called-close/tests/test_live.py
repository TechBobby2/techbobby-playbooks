"""A live re-run of four cells against loopback sockets, straight from the harness."""
from __future__ import annotations

import harness


def test_hold_unread_live():
    result = harness.hold_unread()
    assert result["server"]["state"] == "CLOSE_WAIT"
    assert result["server"]["held"] is True
    assert result["client"]["state"] == "FIN_WAIT2"
    assert result["client"]["held"] is False


def test_read_eof_then_close_live():
    result = harness.read_eof_then_close()
    assert result["server"]["state"] == "none"
    assert result["client"]["state"] == "TIME_WAIT"


def test_close_first_live():
    result = harness.close_first()
    assert result["server"]["state"] == "FIN_WAIT2"
    assert result["server"]["held"] is False
    assert result["client"]["state"] == "CLOSE_WAIT"
    assert result["client"]["held"] is True


def test_asyncio_eof_true_live():
    result = harness.asyncio_eof_true()
    assert result["server"]["state"] == "CLOSE_WAIT"
    assert result["server"]["held"] is True
    assert result["client"]["state"] == "FIN_WAIT2"


def test_backlog_unaccepted_live():
    result = harness.backlog_unaccepted()
    assert result["server"]["state"] == "CLOSE_WAIT"
    assert result["server"]["held"] is False
    assert result["server"]["inode"] == 0
    assert result["client"]["state"] == "FIN_WAIT2"
    assert result["after"]["server"]["state"] == "none"
    assert result["after"]["client"]["state"] == "none"
