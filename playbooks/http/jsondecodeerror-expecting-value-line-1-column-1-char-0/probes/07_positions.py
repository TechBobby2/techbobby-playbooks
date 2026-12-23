"""Where the reported position lands: characters against UTF-8 bytes. 7 cells x 7 runs.

    python3 probes/07_positions.py   -> results/07_positions.json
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

CASES = {
    "korean_error": '{"city": "서울", "x": }',
    "emoji_error": '{"emoji": "😀", }',
    "korean_then_html": '{"name":"가나다"}\n<html>oops</html>',
    "crlf_two_objects": '{"a":1}\r\n{"b":2}',
    "truncated_with_korean": '{"city": "부산", "items": [1, 2',
    "ascii_trailing": '{"ok": true}<!-- -->',
    "bom_then_json": '\ufeff{"ok": true}',
}


def produce(key: str) -> dict:
    text = CASES[key]
    try:
        json.loads(text)
    except json.JSONDecodeError as exc:
        pos = exc.pos
        byte_offset = len(text[:pos].encode("utf-8"))
        line_start = text.rfind("\n", 0, pos) + 1
        line_end = text.find("\n", pos)
        line_text = text[line_start:line_end if line_end != -1 else len(text)]
        record = {
            "key": key, "chars": len(text), "msg": exc.msg,
            "lineno": exc.lineno, "colno": exc.colno, "pos": pos,
            "byte_offset": byte_offset, "bytes_total": len(text.encode("utf-8")),
            "delta": byte_offset - pos, "doc_len": len(exc.doc),
            "doc_is_the_string": exc.doc is text,
            "char_at_pos": text[pos:pos + 1],
            "snippet": text[max(0, pos - 12):pos] + "<<HERE>>" + text[pos:pos + 12],
            "line_text": line_text,
            "pos_is_end": pos == len(text),
        }
        return record
    raise RuntimeError(f"{key} parsed without an error")


def main() -> None:
    runs = 7
    cells = {}
    for key in CASES:
        cells[key] = common.repeat(lambda k=key: produce(k), runs)
        row = cells[key]
        print(f"{key:22} {row['msg']!r:42} line {row['lineno']} col {row['colno']} "
              f"char {row['pos']} byte {row['byte_offset']} delta {row['delta']} "
              f"identical={row['identical_runs']}/{runs}")
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells)},
               "cells": cells, "cases": CASES}
    out = common.save("07_positions.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs")


if __name__ == "__main__":
    main()
