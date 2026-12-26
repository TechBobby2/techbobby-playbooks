"""connbusy.py against the recorded messages and the exception shapes it classifies."""
from __future__ import annotations

import asyncio
import json
import pathlib

import connbusy

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))
COLLISION = json.loads((RESULTS / "02_collision.json").read_text(encoding="utf-8"))
POOL = json.loads((RESULTS / "04_pool.json").read_text(encoding="utf-8"))
CANCEL = json.loads((RESULTS / "03_cancel.json").read_text(encoding="utf-8"))
HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))


def test_classify_named_every_measured_text():
    for kind, record in MODULE["classifications"].items():
        assert record["matches"] is True, kind
        assert connbusy.classify(record["text"]) == kind
    assert connbusy.classify("this is not an asyncpg message") == "other"


def test_every_rule_string_maps_to_its_kind():
    for kind, needle in connbusy.RULES:
        assert connbusy.classify(needle) == kind
    assert len(connbusy.RULES) == MODULE["constants"]["rules"] == 11
    assert len(connbusy.ACTIONS) == MODULE["constants"]["kinds"] == 15


def test_classify_error_by_type_before_text():
    assert connbusy.classify_error(asyncio.CancelledError()) == "cancelled"
    assert connbusy.classify_error(TimeoutError()) == "timeout"


def test_explain_shape_and_measured_messages():
    text = COLLISION["cells"]["gather2"]["error_message"]
    record = connbusy.explain(RuntimeError(text))
    assert record["kind"] == "another-operation"
    assert record["where"] == "client"
    assert record["retry_same_connection"] is True
    assert record["sqlstate"] is None
    assert record["action"] in MODULE["measured_explains"]["another-operation"]["action"]
    for key in ("kind", "where", "retry_same_connection", "sqlstate", "message", "action"):
        assert key in record


def test_explain_measured_pool_and_transaction_messages():
    released = POOL["cells"]["use_after_release"]["second"]["message"]
    assert connbusy.classify(released) == "released"
    assert connbusy.explain(RuntimeError(released))["retry_same_connection"] is False
    aborted = CANCEL["cells"]["timeout_in_tx"]["inside_tx"]["message"]
    assert connbusy.classify(aborted) == "aborted-transaction"
    lost = POOL["cells"]["release_while_busy"]["task"]["message"]
    assert connbusy.classify(lost) == "connection-lost"
    assert connbusy.explain(RuntimeError(lost))["retry_same_connection"] is False


def test_sqlstate_fallback_assigns_server_kind():
    class Fake(Exception):
        sqlstate = "23505"

    assert connbusy.classify_error(Fake("duplicate key value violates unique constraint")) == "server"
    assert connbusy.classify_error(Fake("x")) == "server"


def test_interface_error_is_not_a_postgres_error():
    assert HOST["interface_error_is_postgres_error"] is False
    assert HOST["interface_error_has_sqlstate"] is False
    assert HOST["interface_error_mro"] == ["InterfaceError", "InterfaceMessage", "Exception",
                                           "BaseException", "object"]


def test_one_at_a_time_is_a_per_connection_lock():
    class FakeConn:
        pass

    conn = FakeConn()

    async def run() -> list[int]:
        order = []

        async def task(index: int) -> None:
            async with connbusy.one_at_a_time(conn):
                order.append(index)
                await asyncio.sleep(0.01)

        await asyncio.gather(*[task(i) for i in range(3)])
        return order

    order = asyncio.run(run())
    assert order == [0, 1, 2]
    conn = None
    import gc
    gc.collect()
    assert len(connbusy.LOCKS) == 0


def test_explain_release_context_marks_the_connection_dead():
    guard = "cannot perform operation: another operation is in progress"
    plain = connbusy.explain(RuntimeError(guard))
    release = connbusy.explain(RuntimeError(guard), context="release")
    assert plain["retry_same_connection"] is True and plain["context"] is None
    assert release["kind"] == "another-operation"
    assert release["retry_same_connection"] is False
    assert release["context"] == "release"
    assert "terminated" in release["action"]
    assert release["action"] != plain["action"]
    assert connbusy.explain(RuntimeError("connection is closed"), context="release")[
        "retry_same_connection"] is False


def test_one_at_a_time_handles_an_object_without_weakref():
    class Proxy:
        __slots__ = ("_con", "_holder")

        def __init__(self):
            self._con = None
            self._holder = None

    proxy = Proxy()

    async def run() -> list[int]:
        order = []

        async def task(index: int) -> None:
            async with connbusy.one_at_a_time(proxy):
                order.append(index)
                await asyncio.sleep(0.005)

        await asyncio.gather(*[task(i) for i in range(3)])
        return order

    assert asyncio.run(run()) == [0, 1, 2]
    assert len(connbusy._PINNED) == 0
    assert len(connbusy.LOCKS) == 0


def test_one_at_a_time_does_not_chain_a_weakref_error():
    class Proxy:
        __slots__ = ("_con", "_holder")

    proxy = Proxy()

    async def run():
        try:
            async with connbusy.one_at_a_time(proxy):
                raise ValueError("query failed")
        except ValueError as exc:
            return exc

    exc = asyncio.run(run())
    assert str(exc) == "query failed"
    assert exc.__context__ is None and exc.__cause__ is None
    assert len(connbusy._PINNED) == 0
    assert len(connbusy.LOCKS) == 0
