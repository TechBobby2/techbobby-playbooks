"""The counts quoted in the README, derived from the two record files."""
from __future__ import annotations

import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

import truncation  # noqa: E402

RESULTS = HERE.parent / "results"
OUT = RESULTS / "07_findings.json"

CLIENTS = {
    "http.client read()": "h",
    "http.client read(64) loop": "hamt",
    "requests (buffered)": "rb",
    "requests (streamed)": "rs",
    "httpx (buffered)": "xb",
    "httpx (streamed)": "xs",
    "httpx AsyncClient": "xa",
    "aiohttp (buffered)": "ab",
    "aiohttp (streamed)": "as",
}
ENDINGS = {
    "cl_short_fin": "fin", "cl_short_rst": "rst", "cl_stall": "stall", "cl_exact": "exact",
    "chunk_no_last_fin": "no_last", "chunk_no_last_rst": "no_last_rst",
    "chunk_mid_fin": "mid", "chunk_mid_rst": "mid_rst", "chunk_bad_size": "bad",
    "chunk_ok": "chunk_ok", "gz_short": "gzip", "close_ok": "close",
    "cl_full_rst": "full_rst", "chunk_ok_rst": "chunk_ok_rst",
}


def kind_of_cell(row: dict, summary: dict) -> str | None:
    if not summary["raised"]:
        return None
    names, messages, partials, expected = [], [], [], None
    for run in row["runs"]:
        for item in run.get("chain", []):
            names.append(item["class"])
            messages.append(item["message"] or "")
            if item.get("partial") is not None:
                partials.append(item["partial"])
            if isinstance(item.get("expected"), int) and expected is None:
                expected = item["expected"]
    return truncation.kind_from(sorted(set(names)), " ".join(messages),
                               partials=partials, expected=expected)


def main() -> None:
    matrix = json.loads((RESULTS / "02_matrix.json").read_text(encoding="utf-8"))
    retry = json.loads((RESULTS / "03_retry.json").read_text(encoding="utf-8"))
    findings: dict = {"cells": {}, "per_ending": {}, "stable_cells": 0, "unstable_cells": [],
                      "attr_partial_cells": 0, "message_partial_cells": 0, "raised_cells": 0,
                      "ok_cells": 0}
    for key, row in matrix["rows"].items():
        ending, client = key.split("|")
        summary = row["summary"]
        signature = {(run["outcome"], run["chain"][0]["class"] if run["outcome"] == "raised"
                      else None, run["chain"][0]["message"] if run["outcome"] == "raised" else None)
                     for run in row["runs"]}
        if len(signature) == 1:
            findings["stable_cells"] += 1
        else:
            findings["unstable_cells"].append(key)
        kind = kind_of_cell(row, summary)
        if summary["raised"]:
            findings["raised_cells"] += 1
            if summary.get("partial_chain"):
                findings["attr_partial_cells"] += 1
            text = " ".join(summary["messages"]) + " " + " ".join(summary["classes"])
            if re.search(r"received (\d+) (?:bytes|of)", text) or re.search(
                    r"IncompleteRead\((\d+) bytes read", text):
                findings["message_partial_cells"] += 1
        else:
            findings["ok_cells"] += 1
        findings["cells"][f"{ENDINGS[ending]}|{CLIENTS[client]}"] = {
            "ending": ending, "client": client, "kind": kind,
            "class": summary["classes"][0] if summary["raised"] else None,
            "raised": summary["raised"], "ok": summary["ok"],
            "received": summary["received"]["median"] if summary["received"] else None,
            "partial": (summary["partial_chain"]["median"]
                        if summary.get("partial_chain") else None),
            "partial_outer": (summary["partial"]["median"] if summary["partial"] else None),
            "elapsed_ms": summary["elapsed_ms"]["median"] if summary["elapsed_ms"] else None,
            "message": summary["messages"][0] if summary["messages"] else None,
            "classes": summary["classes"],
        }
    for ending, label in ENDINGS.items():
        kinds = {}
        for client, short in CLIENTS.items():
            cell = findings["cells"][f"{label}|{short}"]
            kinds[short] = cell["kind"] or "none"
        findings["per_ending"][label] = {
            "kinds": kinds,
            "distinct": sorted({value for value in kinds.values() if value != "none"}),
        }
    attr_any = msg_only = no_count = 0
    outer, every = set(), set()
    for row in matrix["rows"].values():
        for run in row["runs"]:
            chain = run.get("chain", [])
            if not chain:
                continue
            outer.add(chain[0]["class"])
            every.update(item["class"] for item in chain)
    for row in matrix["rows"].values():
        if not row["summary"]["raised"]:
            continue
        chain = row["runs"][0]["chain"]
        text = " ".join((item.get("message") or "") for item in chain)
        if any(item.get("partial") is not None for item in chain):
            attr_any += 1
        elif re.search(r"received (\d+) (?:bytes|of)", text) or re.search(
                r"IncompleteRead\((\d+) bytes read", text):
            msg_only += 1
        else:
            no_count += 1
    findings["counts"] = {"attr_any": attr_any, "msg_only": msg_only, "no_count": no_count,
                          "outer_classes": len(outer), "cause_only": len(every - outer)}
    arrivals = [row["arrivals"] for case in retry["cases"].values() for row in case.values()]
    findings["retry"] = {
        "cells": len(arrivals),
        "arrivals_min": min(arrivals), "arrivals_max": max(arrivals),
        "single_arrival_cells": sum(1 for value in arrivals if value == 1),
    }
    findings["silent"] = {
        "http_amt_short": findings["cells"]["fin|hamt"]["received"],
        "http_amt_expected": 1000,
        "gzip_returned": findings["cells"]["gzip|rb"]["received"],
        "gzip_plain": findings["cells"]["gzip|h"]["received"],
        "gzip_whole": 512,
    }
    OUT.write_text(json.dumps(findings, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: findings[key] for key in
                      ("stable_cells", "unstable_cells", "raised_cells", "ok_cells",
                       "attr_partial_cells", "message_partial_cells", "retry", "silent")},
                     indent=1))
    for ending, row in findings["per_ending"].items():
        print(f"{ending:20} {row['distinct']}")


if __name__ == "__main__":
    main()
