"""Every reader against every ending, five times, and the range the five runs make."""
from __future__ import annotations

import json
import pathlib
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

import clients  # noqa: E402
from truncserver import ENDINGS, Origin  # noqa: E402

RUNS = 5
OUT = HERE.parent / "results" / "02_matrix.json"


def summarise(runs: list[dict]) -> dict:
    raised = [run for run in runs if run["outcome"] == "raised"]
    numbers = {}
    for key in ("received", "elapsed_ms"):
        values = [run[key] for run in runs if isinstance(run.get(key), (int, float))]
        numbers[key] = ({"median": statistics.median(values), "min": min(values),
                         "max": max(values)} if values else None)
    partial = []
    for run in raised:
        first = run["chain"][0]
        if first.get("partial") is not None:
            partial.append(first["partial"])
    chain_partial = []
    for run in raised:
        counts = [item["partial"] for item in run["chain"] if item.get("partial") is not None]
        if counts:
            chain_partial.append(max(counts))
    return {
        "raised": len(raised),
        "ok": len(runs) - len(raised),
        "classes": sorted({run["chain"][0]["class"] for run in raised}),
        "messages": sorted({run["chain"][0]["message"] for run in raised}),
        "chain": sorted({run["chain"][0]["module"] + "." + run["chain"][0]["class"]
                         for run in raised}),
        "received": numbers["received"],
        "elapsed_ms": numbers["elapsed_ms"],
        "partial": ({"median": statistics.median(partial), "min": min(partial),
                     "max": max(partial)} if partial else None),
        "partial_chain": ({"median": statistics.median(chain_partial),
                           "min": min(chain_partial), "max": max(chain_partial)}
                          if chain_partial else None),
    }


def main() -> None:
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    report = {"runs_each": RUNS, "started": started,
              "endings": [{"name": ending.name, "note": ending.note,
                           "framing": ending.framing, "declared": ending.declared,
                           "delivered": ending.delivered, "closing": ending.closing,
                           "hold_open_s": ending.hold_open_s, "encoding": ending.encoding}
                          for ending in ENDINGS.values()],
              "clients": list(clients.CLIENTS), "rows": {}}
    total = 0
    with Origin() as origin:
        for ending in ENDINGS:
            for name, call in clients.CLIENTS.items():
                runs = [call(origin.base, ending) for _ in range(RUNS)]
                report["rows"][f"{ending}|{name}"] = {"runs": runs,
                                                      "summary": summarise(runs)}
                summary = report["rows"][f"{ending}|{name}"]["summary"]
                total += RUNS
                print(f"{ending:20} {name:26} raised={summary['raised']}/{RUNS} "
                      f"{'/'.join(summary['classes']) or 'ok'} "
                      f"got={summary['received'] and summary['received']['median']} "
                      f"partial={summary['partial'] and summary['partial']['median']}")
    report["calls"] = total
    report["arrivals"] = len(origin.arrivals) if False else None
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{total} calls recorded")


if __name__ == "__main__":
    main()
