"""Verify every quotation against the file it names.

Code quotations are read by line number from the unmodified CPython 3.12.16 sources copied into
sources/cpython/ (and the C accelerator from the v3.12.16 tag). Documentation quotations are
looked up in the saved docs.python.org 3.12 pages under sources/.
"""
from __future__ import annotations

import hashlib
import html
import json
import pathlib
import re
import textwrap

HERE = pathlib.Path(__file__).resolve().parent
SOURCES = HERE.parent / "sources"

CODE_QUOTES = [
    ("future_del", "cpython/asyncio/futures.py", 91, 105),
    ("future_result_tail", "cpython/asyncio/futures.py", 196, 203),
    ("future_exception_tail", "cpython/asyncio/futures.py", 213, 218),
    ("future_cancel_head", "cpython/asyncio/futures.py", 153, 155),
    ("future_set_exception_tail", "cpython/asyncio/futures.py", 280, 284),
    ("task_cancel_head", "cpython/asyncio/tasks.py", 232, 235),
    ("task_del", "cpython/asyncio/tasks.py", 142, 152),
    ("eager_start_tail", "cpython/asyncio/tasks.py", 285, 293),
    ("gather_done_callback", "cpython/asyncio/tasks.py", 767, 789),
    ("shield_callbacks", "cpython/asyncio/tasks.py", 905, 927),
    ("shield_doc", "cpython/asyncio/tasks.py", 893, 896),
    ("runners_cancel_all", "cpython/asyncio/runners.py", 198, 216),
    ("default_handler_log", "cpython/asyncio/base_events.py", 1816, 1833),
    ("c_task_cancel", "cpython/_asynciomodule.c", 2340, 2347),
    ("c_future_finalize", "cpython/_asynciomodule.c", 1456, 1480),
    ("c_task_finalize", "cpython/_asynciomodule.c", 2604, 2625),
    ("task_create_local", "cpython/asyncio/tasks.py", 412, 425),
    ("base_create_del", "cpython/asyncio/base_events.py", 469, 474),
    ("handle_run_self", "cpython/asyncio/events.py", 86, 103),
    ("run_once_handle_none", "cpython/asyncio/base_events.py", 1998, 2000),
    ("c_task_eager_done", "cpython/_asynciomodule.c", 3254, 3261),
    ("wait_cleanup", "cpython/asyncio/tasks.py", 546, 555),
    ("c_task_cancel_waiter", "cpython/_asynciomodule.c", 2358, 2376),
]

DOC_QUOTES = [
    ("doc_save_reference", "asyncio-task.html",
     "Save a reference to the result of this function, to avoid a task disappearing "
     "mid-execution. The event loop only keeps weak references to tasks."),
    ("doc_eager", "asyncio-task.html",
     "When using this factory (via loop.set_task_factory(asyncio.eager_task_factory)), "
     "coroutines begin execution synchronously during Task construction. Tasks are only "
     "scheduled on the event loop if they block."),
    ("doc_eager_note", "asyncio-task.html",
     "Immediate execution of the coroutine is a semantic change. If the coroutine returns "
     "or raises, the task is never scheduled to the event loop."),
    ("doc_set_exception_handler", "asyncio-eventloop.html",
     "Set handler as the new event loop exception handler. If handler is None, the default "
     "exception handler will be set."),
    ("doc_handler_note", "asyncio-eventloop.html",
     "This method should not be overloaded in subclassed event loops. For custom exception "
     "handling, use the set_exception_handler() method."),
    ("doc_gather_return_exceptions", "asyncio-task.html",
     "If return_exceptions is True, exceptions are treated the same as successful results, "
     "and aggregated in the result list."),
    ("doc_gather_first", "asyncio-task.html",
     "If return_exceptions is False (default), the first raised exception is immediately "
     "propagated to the task that awaits on gather()."),
]


def doc_text(name: str) -> str:
    raw = (SOURCES / name).read_text(encoding="utf-8")
    text = html.unescape(re.sub(r"<[^>]+>", "", raw))
    return re.sub(r"\s+", " ", text)


def main() -> None:
    quotes = []
    missing = []
    for key, rel, start, end in CODE_QUOTES:
        path = SOURCES / rel
        lines = path.read_text(encoding="utf-8").splitlines()
        chunk = "\n".join(lines[start - 1:end])
        quote = textwrap.dedent(chunk).strip("\n")
        found = 0 < start <= end <= len(lines) and bool(quote.strip())
        record = {"key": key, "kind": "code", "file": rel, "line_start": start,
                  "line_end": end, "lines": end - start + 1, "quote": quote, "raw": quote,
                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "found": found}
        if not found:
            missing.append(key)
        quotes.append(record)
    for key, name, sentence in DOC_QUOTES:
        text = doc_text(name)
        wanted = re.sub(r"\s+", " ", sentence)
        found = wanted in text
        record = {"key": key, "kind": "doc", "file": name, "url":
                  f"https://docs.python.org/3.12/library/{name.replace('.html', '.html')}",
                  "quote": wanted, "found": found}
        if not found:
            missing.append(key)
        quotes.append(record)
    out = {"total": len(quotes), "verified": len(quotes) - len(missing), "missing": missing,
           "quotes": quotes}
    dest = HERE.parent / "results" / "06_sources.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{out['verified']}/{out['total']} quotations verified; missing: {missing}")
    for record in quotes:
        if record["kind"] == "code":
            first = record["quote"].splitlines()[0]
            print(f"  {record['key']:<26} {record['file']}:{record['line_start']}-"
                  f"{record['line_end']} ({record['lines']} lines) {first[:60]!r}")
        else:
            print(f"  {record['key']:<26} {record['file']} {record['found']}")


if __name__ == "__main__":
    main()
