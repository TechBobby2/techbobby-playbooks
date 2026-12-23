"""What json.loads(bytes) does with each encoding and BOM. 13 cells x 7 runs.

    python3 probes/03_encodings.py   -> results/03_encodings.json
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

PAYLOAD = '{"city": "서울", "ok": true}'
PAYLOAD_ASCII = '{"ok": true}'

PAYLOADS = {
    "utf8": PAYLOAD.encode("utf-8"),
    "utf8_bom": PAYLOAD.encode("utf-8-sig"),
    "utf16_bom": PAYLOAD.encode("utf-16"),
    "utf16_le_nobom": PAYLOAD.encode("utf-16-le"),
    "utf16_be_nobom": PAYLOAD.encode("utf-16-be"),
    "utf32_bom": PAYLOAD.encode("utf-32"),
    "utf32_le_nobom": PAYLOAD.encode("utf-32-le"),
    "latin1_eacute": '{"city": "café"}'.encode("latin-1"),
    "cp949_korean": PAYLOAD.encode("cp949"),
    "gzip_magic": b"\x1f\x8b\x08\x00\x00\x00\x00\x00{}",
    "empty_bytes": b"",
    "ascii_plus_nul": PAYLOAD_ASCII.encode("ascii") + b"\x00",
    "utf8_bom_only": b"\xef\xbb\xbf",
    "latin1_inside_utf8": b'{"city": "\xe9"}',
}


def produce(key: str) -> dict:
    data = PAYLOADS[key]
    try:
        detected = json.detect_encoding(data)
    except Exception as exc:  # noqa: BLE001
        detected = f"error: {exc}"
    outcome = common.capture(lambda: json.loads(data))
    record = {"key": key, "bytes": len(data), "detected": detected}
    if outcome["ok"]:
        record.update({"ok": True, "value_repr": repr(outcome["value"]),
                       "error_type": None, "error_message": None, "msg": None,
                       "pos": None, "lineno": None, "colno": None})
    else:
        record.update({"ok": False, "value_repr": None,
                       "error_type": outcome["error_type"],
                       "error_message": outcome["error_message"],
                       "msg": outcome.get("msg"), "pos": outcome.get("pos"),
                       "lineno": outcome.get("lineno"), "colno": outcome.get("colno")})
    return record


def main() -> None:
    runs = 7
    cells = {}
    for key in PAYLOADS:
        cells[key] = common.repeat(lambda k=key: produce(k), runs)
        row = cells[key]
        if row["ok"]:
            print(f"{key:20} {row['detected']:10} ok  {row['value_repr']} "
                  f"identical={row['identical_runs']}/{runs}")
        else:
            print(f"{key:20} {row['detected']:10} {row['error_type']}: "
                  f"{row['error_message'][:70]}  identical={row['identical_runs']}/{runs}")
    payload = {"meta": {"cells": len(cells), "runs_each": runs,
                        "runs_total": runs * len(cells)},
               "cells": cells}
    out = common.save("03_encodings.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {runs} runs")


if __name__ == "__main__":
    main()
