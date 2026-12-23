"""Streaming shapes: JSON Lines, SSE lines and raw_decode offsets. 10 cells x 7 runs.

    python3 probes/06_streams.py   -> results/06_streams.json
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402

LINES = ['{"id": 1}', '{"id": 2}', '{"id": ', '{"id": 4}']
BUFFER = '{"a": 1}{"b": 2}{"c": '


def parse_or_fail(text: str, label: str) -> dict:
    outcome = common.capture(lambda: json.loads(text))
    record = {"key": label, "chars": len(text)}
    if outcome["ok"]:
        record.update({"ok": True, "value_repr": repr(outcome["value"]), "msg": None,
                       "lineno": None, "colno": None, "pos": None, "error_message": None})
    else:
        record.update({"ok": False, "value_repr": None, "msg": outcome.get("msg"),
                       "lineno": outcome.get("lineno"), "colno": outcome.get("colno"),
                       "pos": outcome.get("pos"), "error_message": outcome.get("error_message")})
    return record


def raw_decode_steps() -> list[dict]:
    decoder = json.JSONDecoder()
    steps = []
    index = 0
    for step in range(3):
        outcome = common.capture(lambda i=index: decoder.raw_decode(BUFFER, i))
        if outcome["ok"]:
            value, end = outcome["value"]
            steps.append({"step": step + 1, "ok": True, "start": index, "end": end,
                          "value_repr": repr(value), "msg": None, "lineno": None,
                          "colno": None, "pos": None})
            index = end
        else:
            steps.append({"step": step + 1, "ok": False, "start": index, "end": None,
                          "value_repr": None, "msg": outcome.get("msg"),
                          "lineno": outcome.get("lineno"), "colno": outcome.get("colno"),
                          "pos": outcome.get("pos")})
            break
    return steps


def produce(key: str) -> dict:
    if key == "ndjson_line1":
        return parse_or_fail(LINES[0], key)
    if key == "ndjson_line2":
        return parse_or_fail(LINES[1], key)
    if key == "ndjson_line3_broken":
        return parse_or_fail(LINES[2], key)
    if key == "ndjson_line4":
        return parse_or_fail(LINES[3], key)
    if key == "ndjson_whole":
        return parse_or_fail("\n".join(LINES), key)
    if key == "sse_data_line":
        return parse_or_fail('data: {"id": 1}', key)
    if key == "sse_blank_line":
        return parse_or_fail("", key)
    if key == "truncated_pair":
        return parse_or_fail('{"id": 1}{"id": ', key)
    if key == "raw_decode":
        return {"key": key, "steps": raw_decode_steps()}
    raise KeyError(key)


KEYS = ["ndjson_line1", "ndjson_line2", "ndjson_line3_broken", "ndjson_line4",
        "ndjson_whole", "sse_data_line", "sse_blank_line", "truncated_pair", "raw_decode"]


def main() -> None:
    runs = 7
    cells = {}
    for key in KEYS:
        cells[key] = common.repeat(lambda k=key: produce(k), runs)
        row = cells[key]
        if key == "raw_decode":
            for step in row["steps"]:
                print(f"{key:20} step {step['step']}: start {step['start']} "
                      f"{'ok end ' + str(step['end']) if step['ok'] else step['msg'] + ' pos ' + str(step['pos'])}")
        elif row["ok"]:
            print(f"{key:20} ok {row['value_repr']}  identical={row['identical_runs']}/{runs}")
        else:
            print(f"{key:20} {row['msg']!r} line {row['lineno']} col {row['colno']} pos {row['pos']}  "
                  f"identical={row['identical_runs']}/{runs}")
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells), "lines": LINES, "buffer": BUFFER},
               "cells": cells}
    out = common.save("06_streams.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs")


if __name__ == "__main__":
    main()
