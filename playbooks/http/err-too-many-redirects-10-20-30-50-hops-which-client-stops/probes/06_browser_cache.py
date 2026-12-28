#!/usr/bin/env python3
"""Does Chromium ask the server again after a 301, 302, 303, 307 or 308? 5 fresh contexts each."""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "06_browser_cache.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

RUNS = 5
CELLS = [
    ("301", "/p301", "#back301"),
    ("302", "/p302", "#back302"),
    ("303", "/p303", "#back303"),
    ("307", "/p307", "#back307"),
    ("308", "/p308", "#back308"),
    ("301_no_store", "/p301ns", "#backns"),
    ("301_max_age_0", "/p301ma0", "#backma0"),
]


def main() -> None:
    server, port = lab.serve("A")
    base = f"http://127.0.0.1:{port}"
    from playwright.sync_api import sync_playwright

    record = {"meta": {"runs_each": RUNS, "browser_contexts": "fresh per run"}, "cells": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, path, link in CELLS:
            runs = []
            for _ in range(RUNS):
                lab.reset()
                context = browser.new_context()
                page = context.new_page()
                page.goto(f"{base}{path}", wait_until="load")
                first = lab.snapshot()
                page.click(link)
                page.wait_for_load_state("load")
                page.wait_for_timeout(200)
                second = lab.snapshot()
                runs.append({
                    "first_source_hits": first.get(path, 0),
                    "first_target_hits": first.get("/target", 0),
                    "second_source_hits": second.get(path, 0),
                    "second_target_hits": second.get("/target", 0),
                    "final_path": page.url.replace(base, ""),
                    "cached": second.get(path, 0) == first.get(path, 0),
                })
                context.close()
            keys = [json.dumps(run, sort_keys=True) for run in runs]
            first = runs[0]
            first["identical"] = keys.count(keys[0])
            record["cells"][name] = first
            print(name, "first", first["first_source_hits"], "second source",
                  first["second_source_hits"], "cached", first["cached"],
                  f"{first['identical']}/5")
        browser.close()
    record["summary"] = {
        "cached": [name for name, row in record["cells"].items() if row["cached"]],
        "not_cached": [name for name, row in record["cells"].items() if not row["cached"]],
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["summary"]))
    server.shutdown()


if __name__ == "__main__":
    main()
