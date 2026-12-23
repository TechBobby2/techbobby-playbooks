"""The byte offset behind a character index when the body is bytes: BOM and UTF-16.

json.loads(bytes) decodes the payload first, so the exception's doc is the decoded
text and pos counts its characters. These cells compare the offset the old formula
(UTF-8 over the decoded text) gave with the offset in the raw body, once the codec
json.detect_encoding chose and the BOM it removed are carried into byte_offset().

    python3 probes/13_byte_offset.py   -> results/13_byte_offset.json
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(ROOT / "sandbox") not in sys.path:
    sys.path.insert(0, str(ROOT / "sandbox"))

import common  # noqa: E402
import jsonfail  # noqa: E402

CASES = {
    "bom_broken": b"\xef\xbb\xbf" + b'{"a": }',
    "utf16_le_broken": '{"a": }'.encode("utf-16-le"),
    "utf16_bom_broken": '{"a": }'.encode("utf-16"),
    "utf16_le_korean": '{"city": "서울", "x": }'.encode("utf-16-le"),
    "utf16_le_emoji": '{"emoji": "😀", }'.encode("utf-16-le"),
}


def produce(key: str) -> dict:
    raw = CASES[key]
    try:
        json.loads(raw)
    except json.JSONDecodeError as exc:
        prefix_codec, bom_bytes = jsonfail.source_encoding(raw)
        wrong = len(exc.doc[:exc.pos].encode("utf-8"))
        offset = jsonfail.byte_offset(exc.doc, exc.pos, prefix_codec, bom_bytes)
        return {
            "key": key,
            "detected": json.detect_encoding(raw),
            "prefix_codec": prefix_codec,
            "bom_bytes": bom_bytes,
            "chars": len(exc.doc),
            "pos": exc.pos,
            "msg": exc.msg,
            "bytes_total": len(raw),
            "wrong_byte_offset": wrong,
            "byte_offset": offset,
            "byte_at_wrong": repr(raw[wrong:wrong + 2]),
            "byte_at_offset": repr(raw[offset:offset + 2]),
            "decoded_prefix": exc.doc[:8],
        }
    raise RuntimeError(f"{key} parsed without an error")


def main() -> None:
    runs = 7
    cells = {}
    for key in CASES:
        cells[key] = common.repeat(lambda k=key: produce(k), runs)
        row = cells[key]
        print(f"{key:18} detected {row['detected']:12} bom {row['bom_bytes']} "
              f"pos {row['pos']:2} -> old {row['wrong_byte_offset']:2} / new "
              f"{row['byte_offset']:2} of {row['bytes_total']:2} "
              f"(new points at {row['byte_at_offset']}) "
              f"identical={row['identical_runs']}/{runs}")
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells)},
               "cells": cells}
    out = common.save("13_byte_offset.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs")


if __name__ == "__main__":
    main()
