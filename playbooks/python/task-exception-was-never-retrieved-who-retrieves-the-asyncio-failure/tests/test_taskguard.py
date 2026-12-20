"""taskguard.py: the keeper, the context classifier, the warning parser, the AST audit."""
from __future__ import annotations

import asyncio
import gc
import logging
import textwrap

import taskguard as tg


def test_keeper_counts_ok_failed_and_cancelled_and_reports_the_failure():
    async def main():
        errors = []
        keeper = tg.TaskKeeper(on_error=lambda task, exc: errors.append(
            (task.get_name(), type(exc).__name__, str(exc))))

        async def ok():
            return 1

        async def boom():
            raise ValueError("boom")

        async def forever():
            await asyncio.sleep(10)

        keeper.spawn(ok(), name="ok-task")
        keeper.spawn(boom(), name="bad-task")
        keeper.spawn(forever(), name="slow-task")
        assert keeper.pending == 3
        await asyncio.sleep(0.01)
        assert keeper.counts == {"ok": 1, "cancelled": 0, "failed": 1}
        assert errors == [("bad-task", "ValueError", "boom")]
        assert keeper.pending == 1
        result = await keeper.drain(cancel=True)
        assert result == {"count": 1, "ok": 0, "cancelled": 1, "failed": 0, "pending": 0}
        assert keeper.counts == {"ok": 1, "cancelled": 1, "failed": 1}
        assert keeper.pending == 0

    asyncio.run(main())


def test_keeper_default_names_and_drain_without_pending_tasks():
    async def main():
        keeper = tg.TaskKeeper()

        async def ok():
            return 1

        first = keeper.spawn(ok())
        second = keeper.spawn(ok())
        assert first.get_name() == "bg-1" and second.get_name() == "bg-2"
        await asyncio.sleep(0.01)
        assert keeper.counts == {"ok": 2, "cancelled": 0, "failed": 0}
        assert await keeper.drain() == {"count": 0, "ok": 0, "cancelled": 0, "failed": 0,
                                        "pending": 0}

    asyncio.run(main())


def test_keeper_drain_timeout_leaves_a_stubborn_task_pending():
    async def main():
        keeper = tg.TaskKeeper()

        async def slow():
            await asyncio.sleep(0.2)
            return 1

        keeper.spawn(slow())
        result = await keeper.drain(timeout=0.01)
        assert result["count"] == 1 and result["pending"] == 1 and result["ok"] == 0
        result = await keeper.drain()
        assert result == {"count": 1, "ok": 1, "cancelled": 0, "failed": 0, "pending": 0}

    asyncio.run(main())


def test_a_keeper_failure_produces_no_unretrieved_warning_at_gc():
    async def main():
        contexts = []
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda loop, context: contexts.append(context))
        keeper = tg.TaskKeeper()

        async def boom():
            raise ValueError("boom")

        keeper.spawn(boom())
        await asyncio.sleep(0.01)
        gc.collect()
        assert keeper.counts["failed"] == 1
        assert contexts == []

    asyncio.run(main())


def test_a_discarded_task_does_produce_the_warning_this_module_prevents():
    async def main():
        contexts = []
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda loop, context: contexts.append(context))

        async def boom():
            raise ValueError("boom")

        asyncio.create_task(boom())
        await asyncio.sleep(0)
        assert [tg.classify_context(context) for context in contexts] == [
            "task_exception_unretrieved"]
        assert sorted(contexts[0]) == ["exception", "future", "message"]

    asyncio.run(main())


def test_keeper_drain_retrieves_a_failure_that_finished_while_waiting():
    async def main():
        contexts = []
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda loop, context: contexts.append(context))
        errors = []
        keeper = tg.TaskKeeper(on_error=lambda task, exc: errors.append(str(exc)))

        async def boom_later():
            await asyncio.sleep(0.02)
            raise ValueError("late")

        keeper.spawn(boom_later())
        result = await keeper.drain()
        gc.collect()
        assert result == {"count": 1, "ok": 0, "cancelled": 0, "failed": 1, "pending": 0}
        assert errors == ["late"]
        assert contexts == []

    asyncio.run(main())


def test_classify_context_names_the_four_messages_and_other():
    assert tg.classify_context({"message": "Task exception was never retrieved"}) == \
        "task_exception_unretrieved"
    assert tg.classify_context({"message": "_GatheringFuture exception was never retrieved"}) == \
        "future_exception_unretrieved"
    assert tg.classify_context({"message": "Task was destroyed but it is pending!"}) == \
        "task_destroyed_pending"
    assert tg.classify_context(
        {"message": "unhandled exception during asyncio.run() shutdown"}) == \
        "run_shutdown_unhandled"
    assert tg.classify_context({"message": "something else"}) == "other"
    assert tg.classify_context({}) == "other"


def test_parse_warning_reads_the_task_block():
    text = ("Task exception was never retrieved\n"
            "future: <Task finished name='Task-2' coro=<fail() done, defined at "
            "/app/case.py:51> exception=ValueError('boom')>\n"
            "Traceback (most recent call last):\n"
            "  File \"/app/case.py\", line 53, in fail\n"
            "    raise ValueError(\"boom\")\n"
            "ValueError: boom\n")
    report = tg.parse_warning(text)
    assert report["kind"] == "task_exception_unretrieved"
    assert report["name"] == "Task-2"
    assert report["coro"] == "fail()"
    assert report["defined_at"] == "/app/case.py:51"
    assert report["exception"] == "ValueError('boom')"


def test_parse_warning_reads_the_gathering_future_block():
    report = tg.parse_warning("_GatheringFuture exception was never retrieved\n"
                              "future: <_GatheringFuture finished exception=ValueError('boom')>")
    assert report["kind"] == "future_exception_unretrieved"
    assert report["name"] is None and report["coro"] is None
    assert report["exception"] == "ValueError('boom')"


def test_parse_warning_reads_the_pending_destroyed_block():
    report = tg.parse_warning(
        "Task was destroyed but it is pending!\n"
        "task: <Task pending name='Task-2' coro=<qworker() done, defined at /x.py:3> "
        "wait_for=<Future pending cb=[Task.task_wakeup()]>>")
    assert report["kind"] == "task_destroyed_pending"
    assert report["name"] == "Task-2" and report["coro"] == "qworker()"
    assert report["defined_at"] == "/x.py:3"
    assert report["exception"] is None


def test_parse_warning_reads_the_run_shutdown_block():
    report = tg.parse_warning(
        "unhandled exception during asyncio.run() shutdown\n"
        "task: <Task finished name='Task-6' coro=<stubborn() done, defined at /x.py:35> "
        "exception=ValueError('refused-cancel')>")
    assert report["kind"] == "run_shutdown_unhandled"
    assert report["name"] == "Task-6"
    assert report["exception"] == "ValueError('refused-cancel')"


def test_parse_warning_returns_none_for_other_text():
    assert tg.parse_warning("") is None
    assert tg.parse_warning("some unrelated log line") is None


def test_audit_source_lists_discarded_calls_only():
    source = textwrap.dedent("""\
        import asyncio

        async def main():
            asyncio.create_task(job())              # line 4: discarded
            task = asyncio.create_task(job())       # kept
            await task
            asyncio.gather(job(), job())            # line 7: discarded
            loop = asyncio.get_running_loop()
            loop.create_task(job())                 # line 9: discarded
            asyncio.ensure_future(job())            # line 10: discarded
            return asyncio.create_task(job())       # returned
    """)
    findings = tg.audit_source(source)
    assert [(item["line"], item["call"]) for item in findings] == [
        (4, "create_task"), (7, "gather"), (9, "create_task"), (10, "ensure_future")]
    assert all(item["reason"] == "discarded_result" for item in findings)


def test_audit_source_returns_nothing_for_a_keeper_call():
    source = "keeper.spawn(job())\ntask = keeper.spawn(job())\n"
    assert tg.audit_source(source) == []


def test_keeper_drain_has_a_default_timeout_so_it_cannot_wait_forever():
    import inspect

    parameter = inspect.signature(tg.TaskKeeper.drain).parameters["timeout"]
    assert parameter.default is not None and parameter.default > 0

    async def main():
        keeper = tg.TaskKeeper()

        async def slow():
            await asyncio.sleep(10)

        keeper.spawn(slow())
        result = await keeper.drain(cancel=True)
        assert result == {"count": 1, "ok": 0, "cancelled": 1, "failed": 0, "pending": 0}

    asyncio.run(main())


def test_an_on_error_that_raises_is_logged_by_taskguard_and_contained():
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    logger = logging.getLogger("taskguard")
    handler = Capture()
    logger.addHandler(handler)
    try:
        async def main():
            contexts = []
            loop = asyncio.get_running_loop()
            loop.set_exception_handler(lambda loop, context: contexts.append(context))

            def broken(task, exc):
                raise RuntimeError("reporter failed")

            keeper = tg.TaskKeeper(on_error=broken)

            async def boom():
                raise ValueError("boom")

            keeper.spawn(boom(), name="bad-task")
            await asyncio.sleep(0.01)
            gc.collect()
            assert keeper.counts == {"ok": 0, "cancelled": 0, "failed": 1}
            assert keeper.pending == 0
            assert contexts == []

        asyncio.run(main())
    finally:
        logger.removeHandler(handler)
    assert any("on_error failed for task bad-task" in record.getMessage()
               for record in records)
    assert any(record.exc_info and record.exc_info[0] is RuntimeError for record in records)


def test_report_task_error_logs_one_error_record_with_exc_info():
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    logger = logging.getLogger("taskguard-test")
    logger.addHandler(Capture())
    logger.setLevel(logging.DEBUG)

    async def main():
        async def boom():
            raise ValueError("boom")

        task = asyncio.create_task(boom(), name="bad-task")
        try:
            await task
        except ValueError as exc:
            tg.report_task_error(task, exc, logger=logger)

    asyncio.run(main())
    assert len(records) == 1
    record = records[0]
    assert record.levelname == "ERROR" and record.name == "taskguard-test"
    assert record.getMessage() == "task bad-task failed: ValueError: boom"
    assert record.exc_info[0] is ValueError
