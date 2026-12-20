"""The quotation record: every quotation located, hashed, and holding its expected anchor."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SOURCES = json.loads((HERE / "results" / "06_sources.json").read_text(encoding="utf-8"))
ROOT = HERE / "sources"
BY_KEY = {quote["key"]: quote for quote in SOURCES["quotes"]}

ANCHORS = {
    "future_del": ["f'{self.__class__.__name__} exception was never retrieved'",
                   "'exception': exc", "'future': self",
                   "self._loop.call_exception_handler(context)"],
    "future_result_tail": ["self.__log_traceback = False", "raise self._exception"],
    "future_exception_tail": ["self.__log_traceback = False", "return self._exception"],
    "future_cancel_head": ["self.__log_traceback = False", "if self._state != _PENDING:"],
    "future_set_exception_tail": ["self.__log_traceback = True"],
    "task_cancel_head": ["self._log_traceback = False", "if self.done():", "return False"],
    "task_del": ["'message': 'Task was destroyed but it is pending!'", "'task': self"],
    "eager_start_tail": ["self._coro = None", "_register_task(self)"],
    "gather_done_callback": ["exc = fut.exception()", "outer.set_exception(exc)",
                             "fut.exception()"],
    "shield_callbacks": ["inner.remove_done_callback(_inner_done_callback)",
                         "inner.exception()"],
    "shield_doc": ["Save a reference to tasks passed to this function"],
    "runners_cancel_all": ["unhandled exception during asyncio.run() shutdown",
                           "task.cancel()", "tasks.gather(*to_cancel, return_exceptions=True)"],
    "default_handler_log": ["log_lines = [message]", "value = repr(value)",
                            "logger.error('\\n'.join(log_lines), exc_info=exc_info)"],
    "c_task_cancel": ["self->task_log_tb = 0;", "Py_RETURN_FALSE;"],
    "c_future_finalize": ["\"%s exception was never retrieved\"", "fut->fut_log_tb = 0;",
                          "&_Py_ID(future), (PyObject*)fut"],
    "c_task_finalize": ["Task was destroyed but it is pending!", "&_Py_ID(task)"],
    "task_create_local": ["def create_task(", "task = loop.create_task(coro)",
                          "_set_task_name(task, name)", "return task"],
    "base_create_del": ["gh-128552", "task.exception().__traceback__->BaseEventLoop.create_task->task",
                        "finally:", "del task"],
    "handle_run_self": ["def _run(self):",
                        "self = None  # Needed to break cycles when an exception occurs."],
    "run_once_handle_none": ["handle._run()",
                             "handle = None  # Needed to break cycles when an exception occurs."],
    "c_task_eager_done": ["if (task->task_state == STATE_PENDING)", "register_task",
                          "Py_CLEAR(task->task_coro);"],
    "wait_cleanup": ["await waiter", "finally:", "f.remove_done_callback(_on_completion)"],
    "c_task_cancel_waiter": ["if (self->task_fut_waiter)", "&_Py_ID(cancel), msg",
                             "Py_RETURN_TRUE;"],
}


def test_every_quotation_was_found_and_none_is_missing():
    assert SOURCES["total"] == 30
    assert SOURCES["verified"] == 30
    assert SOURCES["missing"] == []
    assert len(BY_KEY) == 30


def test_code_quote_line_ranges_and_hashes_match_the_copied_sources():
    for key, quote in BY_KEY.items():
        if quote["kind"] != "code":
            continue
        path = ROOT / quote["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        assert quote["found"] is True, key
        assert 1 <= quote["line_start"] < quote["line_end"] <= len(lines), key
        assert quote["lines"] == quote["line_end"] - quote["line_start"] + 1, key
        assert quote["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest(), key
        chunk = "\n".join(lines[quote["line_start"] - 1:quote["line_end"]])
        assert quote["quote"].splitlines()[0] in chunk, key


def test_code_quotes_hold_their_anchor_lines():
    for key, needles in ANCHORS.items():
        text = BY_KEY[key]["quote"]
        for needle in needles:
            assert needle in text, (key, needle)


def test_doc_quotes_were_found_on_the_saved_pages():
    for key, quote in BY_KEY.items():
        if quote["kind"] != "doc":
            continue
        assert quote["found"] is True, key
        assert quote["file"].endswith(".html")
        assert (ROOT / quote["file"]).exists(), key


def test_twenty_three_code_quotes_and_seven_doc_quotes():
    code = [quote for quote in BY_KEY.values() if quote["kind"] == "code"]
    docs = [quote for quote in BY_KEY.values() if quote["kind"] == "doc"]
    assert len(code) == 23 and len(docs) == 7
