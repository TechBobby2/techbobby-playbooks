"""A larger-sample stability check on the headline cells.

Each of the six cells behind the headline codes (52, 56, 18, 56 on a short body, and the
TLS 1.3 and TLS 1.2 client-certificate pair) is run 30 more times, with a fresh server per
run, and compared with the seven-run record in results/02_cells.json: the exit code, the
message, and how the duration moved.

    python3 probes/05_stability.py

Writes results/05_stability.json.
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

from cells import BY_NAME  # noqa: E402
from curlcase import ensure_cert, run_cell  # noqa: E402

CELLS = [
    "empty_after_read_fin",     # 52
    "read_then_rst",            # 56
    "cl100_half_fin",           # 18
    "cl100_half_rst",           # 56
    "tls13_client_cert_missing",  # 56, TLS 1.3 certificate_required alert
    "tls12_client_cert_missing",  # 35, the same refusal during the handshake
]
RUNS = 30


def p90(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(0.9 * (len(ordered) - 1))))]


def main() -> None:
    ensure_cert()
    recorded = json.loads((RESULTS / "02_cells.json").read_text(encoding="utf-8"))
    out: dict = {"runs_each": RUNS, "cells": {}}
    for name in CELLS:
        cell = run_cell(BY_NAME[name], RUNS)
        summary = cell["summary"]
        base = recorded["cells"][name]["summary"]
        durations = sorted(run["duration_ms"] for run in cell["runs"])
        extra = {
            "runs": len(cell["runs"]),
            "exit": summary["exit"],
            "exits": summary["exits"],
            "stable": summary["stable"],
            "message": summary["message"],
            "message_counts": summary["message_counts"],
            "duration_ms": {
                "min": durations[0],
                "median": durations[len(durations) // 2],
                "max": durations[-1],
                "p90": round(p90(durations), 1),
            },
        }
        same_exit = summary["exit"] == base["exit"]
        same_message = summary["message"] == base["message"]
        out["cells"][name] = {
            "group": cell["group"],
            "args": cell["args"],
            "recorded": {"runs": len(recorded["cells"][name]["runs"]),
                         "exit": base["exit"], "message": base["message"],
                         "duration_ms": base["duration_ms"]},
            "extra": extra,
            "same_exit": same_exit,
            "same_message": same_message,
            "all_runs_same_as_recorded": (same_exit and same_message and summary["stable"]
                                          and all(run["exit"] == base["exit"]
                                                  for run in cell["runs"])),
            "median_delta_ms": round(extra["duration_ms"]["median"]
                                     - base["duration_ms"]["median"], 1),
        }
        print(f"{name:<28} exit={extra['exit']:>3} stable={extra['stable']!s:<5} "
              f"recorded_med={base['duration_ms']['median']:>6.1f} "
              f"extra_med={extra['duration_ms']['median']:>6.1f} "
              f"range={durations[0]:.1f}-{durations[-1]:.1f} "
              f"same={out['cells'][name]['all_runs_same_as_recorded']}")
    stable = sum(1 for cell in out["cells"].values() if cell["all_runs_same_as_recorded"])
    deltas = {name: abs(cell["median_delta_ms"]) for name, cell in out["cells"].items()}
    widest_cell = max(deltas, key=deltas.get)
    widest_extra = out["cells"][widest_cell]["extra"]["duration_ms"]
    widest_recorded = out["cells"][widest_cell]["recorded"]["duration_ms"]
    out.update({
        "cells_count": len(CELLS),
        "total_runs": sum(cell["extra"]["runs"] for cell in out["cells"].values()),
        "stable_cells": stable,
        "summaries": {
            "runs": RUNS,
            "cells": len(CELLS),
            "total": sum(cell["extra"]["runs"] for cell in out["cells"].values()),
            "stable": stable,
            "max_delta_ms": deltas[widest_cell],
            "widest_cell": widest_cell,
            "widest_delta_ms": out["cells"][widest_cell]["median_delta_ms"],
            "widest_extra": widest_extra,
            "widest_recorded": widest_recorded,
        },
    })
    (RESULTS / "05_stability.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n{len(CELLS)} cells x {RUNS} runs = {out['total_runs']} runs; "
          f"{stable}/{len(CELLS)} matched the seven-run record; "
          f"largest median move {deltas[widest_cell]} ms on {widest_cell}")
    if stable != len(CELLS):
        raise SystemExit("a headline cell did not reproduce its recorded exit and message")


if __name__ == "__main__":
    main()
