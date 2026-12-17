#!/usr/bin/env python3
"""The same sixteen byte strings under seven codecs, five runs each.

Each cell records what the decode returned or the four fields an exception carries: the codec,
the byte offset, the byte after it, and the reason. A cell that decodes is recorded with its
character count and whether the result begins with a BOM character, because a decode that
returns text is not the same as a decode that returns the text that was written.
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import textprobe  # noqa: E402

RUNS = 5


def main() -> None:
    payloads = textprobe.payloads()
    codecs = textprobe.CODECS
    record = {"runs_each": RUNS, "codecs": codecs, "payloads": {}, "consistent": True}
    for key, payload in payloads.items():
        data = payload["bytes"]
        per_codec = {}
        for codec in codecs:
            runs = [textprobe.cell(data, codec) for _ in range(RUNS)]
            first = runs[0]
            same = all({k: run[k] for k in ("ok", "start", "end", "reason", "chars")} ==
                       {k: first[k] for k in ("ok", "start", "end", "reason", "chars")}
                       for run in runs)
            if not same:
                record["consistent"] = False
            per_codec[codec] = {k: first[k] for k in
                                ("ok", "chars", "start", "end", "reason", "object_len",
                                 "message", "bom")}
            per_codec[codec]["runs_identical"] = same
        record["payloads"][key] = {
            "label": payload["label"], "hex": data.hex(), "length": len(data),
            "cells": per_codec,
            "decodes_in": [codec for codec in codecs if per_codec[codec]["ok"]],
            "raises_in": [codec for codec in codecs if not per_codec[codec]["ok"]],
        }
        ok = record["payloads"][key]["decodes_in"]
        print(f"{key:18} {len(ok)}/{len(codecs)} decode: {','.join(ok)}")

    reasons = {}
    for key, payload in record["payloads"].items():
        for codec, cell in payload["cells"].items():
            if not cell["ok"]:
                reasons.setdefault(cell["reason"], []).append(f"{key}/{codec}")
    record["reasons"] = {reason: len(hits) for reason, hits in reasons.items()}
    textprobe.write("02_codecs.json", record)
    print("reasons:", record["reasons"])
    print("consistent across runs:", record["consistent"])


if __name__ == "__main__":
    main()
