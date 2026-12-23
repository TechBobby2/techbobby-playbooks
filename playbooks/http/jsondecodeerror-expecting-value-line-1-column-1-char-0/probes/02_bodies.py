"""What json.loads() reports for each shape of non-JSON body. 20+ cells x 7 runs.

    python3 probes/02_bodies.py   -> results/02_bodies.json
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

BODIES = {
    "empty": "",
    "spaces": "   ",
    "newline_spaces": " \n  ",
    "html_page": ("<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head>"
                  "<body><h1>502 Bad Gateway</h1></body></html>"),
    "html_leading_newline": "\n<!DOCTYPE html><html></html>",
    "plain_text": "Bad Gateway",
    "raw_http_response": "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true}",
    "single_quotes": "{'a': 1}",
    "trailing_comma": '{"a": 1,}',
    "truncated_object": '{"a": 1',
    "unterminated_string": '{"a": "val',
    "two_objects": '{"a":1}\n{"b":2}',
    "comma_list": "1,2",
    "bom_string": "\ufeff{\"a\": 1}",
    "null_scalar": "null",
    "nan_literal": "NaN",
    "infinity_literal": "Infinity",
    "leading_space_ok": '  {"a":1}',
    "garbage_after": '{"a":1} garbage',
    "trailing_newline_ok": '{"a":1}\n',
    "korean_error": '{"city": "서울", "x": }',
    "emoji_error": '{"emoji": "😀", }',
    "crlf_two_objects": '{"a":1}\r\n{"b":2}',
    "sse_line": 'data: {"id": 1}',
    "gzip_text": "\x1f\x8b\x08\x00{}",
}


def produce(key: str) -> dict:
    body = BODIES[key]
    outcome = common.capture(lambda: json.loads(body))
    record = {"key": key, "chars": len(body)}
    if outcome["ok"]:
        record.update({"ok": True, "value_repr": repr(outcome["value"]),
                       "msg": None, "lineno": None, "colno": None, "pos": None,
                       "doc_len": None, "error_message": None})
    else:
        record.update({"ok": False, "value_repr": None, "msg": outcome.get("msg"),
                       "lineno": outcome.get("lineno"), "colno": outcome.get("colno"),
                       "pos": outcome.get("pos"), "doc_len": outcome.get("doc_len"),
                       "error_message": outcome.get("error_message")})
    return record


def main() -> None:
    runs = 7
    cells = {}
    for key in BODIES:
        cells[key] = common.repeat(lambda k=key: produce(k), runs)
        row = cells[key]
        if row["ok"]:
            print(f"{key:22} ok -> {row['value_repr']}  identical={row['identical_runs']}/{runs}")
        else:
            print(f"{key:22} {row['msg']!r} line {row['lineno']} col {row['colno']} "
                  f"pos {row['pos']}  identical={row['identical_runs']}/{runs}")
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells)},
               "cells": cells, "bodies": BODIES}
    out = common.save("02_bodies.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs")


if __name__ == "__main__":
    main()
