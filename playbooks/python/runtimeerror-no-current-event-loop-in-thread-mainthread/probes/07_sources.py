#!/usr/bin/env python3
"""Verify every quotation against the saved documentation page or CPython source range."""
from __future__ import annotations

import html
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "07_sources.json"

DOC_QUOTES = [
    {"key": "get_event_loop_behavior", "page": "asyncio-eventloop.html",
     "anchor": "asyncio.get_event_loop",
     "quote": "When called from a coroutine or a callback (e.g. scheduled with call_soon or "
              "similar API), this function will always return the running event loop. If there "
              "is no running event loop set, the function will return the result of the "
              "get_event_loop_policy().get_event_loop() call."},
    {"key": "get_event_loop_prefer", "page": "asyncio-eventloop.html",
     "anchor": "asyncio.get_event_loop",
     "quote": "Because this function has rather complex behavior (especially when custom event "
              "loop policies are in use), using the get_running_loop() function is preferred to "
              "get_event_loop() in coroutines and callbacks."},
    {"key": "get_event_loop_deprecated", "page": "asyncio-eventloop.html",
     "anchor": "asyncio.get_event_loop",
     "quote": "Deprecated since version 3.12: Deprecation warning is emitted if there is no "
              "current event loop. In some future Python release this will become an error."},
    {"key": "get_event_loop_higher", "page": "asyncio-eventloop.html",
     "anchor": "asyncio.get_event_loop",
     "quote": "As noted above, consider using the higher-level asyncio.run() function, instead "
              "of using these lower level functions to manually create and close an event loop."},
    {"key": "get_running_loop", "page": "asyncio-eventloop.html",
     "anchor": "asyncio.get_running_loop",
     "quote": "Return the running event loop in the current OS thread. Raise a RuntimeError if "
              "there is no running event loop. This function can only be called from a "
              "coroutine or a callback."},
    {"key": "set_event_loop", "page": "asyncio-eventloop.html", "anchor": "asyncio.set_event_loop",
     "quote": "Set loop as the current event loop for the current OS thread."},
    {"key": "new_event_loop", "page": "asyncio-eventloop.html", "anchor": "asyncio.new_event_loop",
     "quote": "Create and return a new event loop object."},
    {"key": "run_intro", "page": "asyncio-runner.html", "anchor": "asyncio.run",
     "quote": "Execute the coroutine coro and return the result. This function runs the passed "
              "coroutine, taking care of managing the asyncio event loop, finalizing asynchronous "
              "generators, and closing the executor. This function cannot be called when another "
              "asyncio event loop is running in the same thread."},
    {"key": "run_closed", "page": "asyncio-runner.html", "anchor": "asyncio.run",
     "quote": "If loop_factory is not None, it is used to create a new event loop; otherwise "
              "asyncio.new_event_loop() is used. The loop is closed at the end. This function "
              "should be used as a main entry point for asyncio programs, and should ideally "
              "only be called once."},
    {"key": "runner_class", "page": "asyncio-runner.html", "anchor": "asyncio.Runner",
     "quote": "A context manager that simplifies multiple async function calls in the same "
              "context. Sometimes several top-level async functions should be called in the same "
              "event loop and contextvars.Context."},
    {"key": "runner_set_current", "page": "asyncio-runner.html", "anchor": "asyncio.Runner",
     "quote": "By default asyncio.new_event_loop() is used and set as current event loop with "
              "asyncio.set_event_loop() if loop_factory is None."},
    {"key": "runner_run", "page": "asyncio-runner.html", "anchor": "asyncio.Runner.run",
     "quote": "Run a coroutine coro in the embedded loop. Return the coroutine\u2019s result or "
              "raise its exception."},
    {"key": "runner_close", "page": "asyncio-runner.html", "anchor": "asyncio.Runner.close",
     "quote": "Close the runner. Finalize asynchronous generators, shutdown default executor, "
              "close the event loop and release embedded contextvars.Context."},
    {"key": "runner_get_loop", "page": "asyncio-runner.html", "anchor": "asyncio.Runner.get_loop",
     "quote": "Return the event loop associated with the runner instance. Note Runner uses the "
              "lazy initialization strategy, its constructor doesn\u2019t initialize underlying "
              "low-level structures. Embedded loop and context are created at the with body "
              "entering or the first call of run() or get_loop()."},
    {"key": "policy_get", "page": "asyncio-policy.html", "anchor": "asyncio.get_event_loop_policy",
     "quote": "Return the current process-wide policy."},
    {"key": "policy_default", "page": "asyncio-policy.html",
     "anchor": "asyncio.DefaultEventLoopPolicy",
     "quote": "The default asyncio policy. Uses SelectorEventLoop on Unix and ProactorEventLoop "
              "on Windows."},
    {"key": "py314_get_event_loop_changed", "page": "asyncio-eventloop.html", "series": "3.14",
     "url": "https://docs.python.org/3.14/library/asyncio-eventloop.html#asyncio.get_event_loop",
     "quote": "Changed in version 3.14: Raises a RuntimeError if there is no current event "
              "loop. See Replacing get_event_loop() for how to update code which relied on the "
              "event loop being created implicitly."},
    {"key": "py314_replacing_get_event_loop", "page": "asyncio-eventloop.html", "series": "3.14",
     "url": "https://docs.python.org/3.14/library/asyncio-eventloop.html#replacing-get-event-loop",
     "quote": "Since Python 3.14, get_event_loop() no longer implicitly creates an event loop. "
              "There are a few patterns which relied on that, and most of them can be replaced "
              "with asyncio.run()."},
    {"key": "py314_policy_note", "page": "asyncio-eventloop.html", "series": "3.14",
     "url": "https://docs.python.org/3.14/library/asyncio-eventloop.html#asyncio.get_event_loop",
     "quote": "The asyncio policy system is deprecated and will be removed in Python 3.16; "
              "from there on, this function will return the current running event loop if "
              "present else it will return the loop set by set_event_loop()."},
    {"key": "py314_whatsnew_removed", "page": "whatsnew-3.14.html", "series": "3.14",
     "url": "https://docs.python.org/3.14/whatsnew/3.14.html#asyncio",
     "quote": "asyncio.get_event_loop() now raises a RuntimeError if there is no current event "
              "loop, and no longer implicitly creates an event loop."},
]

SOURCE_QUOTES = [
    {"key": "events_policy_doc", "file": "Lib/asyncio/events.py", "path": "src/events.py",
     "start": 652, "end": 663},
    {"key": "events_get_event_loop", "file": "Lib/asyncio/events.py", "path": "src/events.py",
     "start": 674, "end": 705},
    {"key": "events_set_event_loop", "file": "Lib/asyncio/events.py", "path": "src/events.py",
     "start": 707, "end": 712},
    {"key": "events_module_get", "file": "Lib/asyncio/events.py", "path": "src/events.py",
     "start": 800, "end": 813},
    {"key": "runners_run_guard", "file": "Lib/asyncio/runners.py", "path": "src/runners.py",
     "start": 188, "end": 195},
    {"key": "runners_run_guard2", "file": "Lib/asyncio/runners.py", "path": "src/runners.py",
     "start": 86, "end": 94},
    {"key": "runners_lazy_init", "file": "Lib/asyncio/runners.py", "path": "src/runners.py",
     "start": 131, "end": 148},
    {"key": "base_check_closed", "file": "Lib/asyncio/base_events.py",
     "path": "src/base_events.py", "start": 543, "end": 545},
    {"key": "base_check_running", "file": "Lib/asyncio/base_events.py",
     "path": "src/base_events.py", "start": 624, "end": 629},
    {"key": "base_run_until", "file": "Lib/asyncio/base_events.py",
     "path": "src/base_events.py", "start": 655, "end": 667},
    {"key": "base_close", "file": "Lib/asyncio/base_events.py", "path": "src/base_events.py",
     "start": 701, "end": 722},
    {"key": "py314_events_get_event_loop", "file": "Lib/asyncio/events.py",
     "path": "src314/events.py", "series": "3.14", "tag": "v3.14.10",
     "start": 712, "end": 722},
]


def normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return text.strip()


def page_text(folder: str, page: str) -> str:
    raw = (SOURCES / folder / page).read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S)
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def doc_folder(series: str) -> str:
    return "docs" if series == "3.12" else "docs" + series.replace(".", "")


def main() -> None:
    quotes = []
    missed = 0
    for quote in DOC_QUOTES:
        series = quote.get("series", "3.12")
        haystack = page_text(doc_folder(series), quote["page"])
        found = normalize(quote["quote"]) in haystack
        missed += 0 if found else 1
        url = quote.get("url") or (f"https://docs.python.org/{series}/library/{quote['page']}"
                                   + ("#" + quote["anchor"] if quote.get("anchor") else ""))
        quotes.append({"key": quote["key"], "kind": "doc", "page": quote["page"],
                       "series": series, "url": url, "quote": quote["quote"],
                       "verified": found})
    for quote in SOURCE_QUOTES:
        series = quote.get("series", "3.12")
        tag = quote.get("tag", "v3.12.16")
        lines = (SOURCES / quote["path"]).read_text(encoding="utf-8").splitlines()
        chunk = lines[quote["start"] - 1:quote["end"]]
        url = (f"https://github.com/python/cpython/blob/{tag}/"
               + quote["file"].replace("__", "/")
               + f"#L{quote['start']}-L{quote['end']}")
        quotes.append({"key": quote["key"], "kind": "source", "file": quote["file"],
                       "series": series, "start": quote["start"], "end": quote["end"],
                       "lines": chunk, "url": url,
                       "verified": bool(chunk and "".join(chunk).strip())})
    docs = [quote for quote in quotes if quote["kind"] == "doc"]
    source = [quote for quote in quotes if quote["kind"] == "source"]
    record = {
        "total": len(quotes), "verified": sum(1 for quote in quotes if quote["verified"]),
        "docs_total": len(docs), "docs_verified": sum(1 for quote in docs if quote["verified"]),
        "source_total": len(source),
        "source_verified": sum(1 for quote in source if quote["verified"]),
        "docs_314": sum(1 for quote in docs if quote.get("series") == "3.14"),
        "source_314": sum(1 for quote in source if quote.get("series") == "3.14"),
        "quotes": quotes,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"sources: {record['verified']} of {record['total']} verified "
          f"({record['docs_verified']}/{record['docs_total']} docs, "
          f"{record['source_verified']}/{record['source_total']} source ranges)")
    for quote in quotes:
        if not quote["verified"]:
            print("  MISSING:", quote["key"], quote.get("page") or quote.get("file"))
            missed += 1
    if missed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
