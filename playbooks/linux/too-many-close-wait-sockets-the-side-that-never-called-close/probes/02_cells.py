"""Run every socket-state cell RUNS times and record the endpoints each time.

    python3 probes/02_cells.py            # all cells, 7 runs each -> results/02_cells.json
    python3 probes/02_cells.py hold_unread http_keepalive   # selected cells only
"""
from __future__ import annotations

import json
import pathlib
import sys
from collections import Counter

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sandbox"))

import cells  # noqa: E402
import harness  # noqa: E402

OUT = ROOT / "results" / "02_cells.json"
RUNS = 7


def signature(result: dict) -> str:
    return json.dumps({
        "server": [result["server"]["state"], result["server"]["held"]],
        "client": [result["client"]["state"], result["client"]["held"]],
        "after": None if result["after"] is None else [
            result["after"]["server"]["state"], result["after"]["server"]["held"],
            result["after"]["client"]["state"], result["after"]["client"]["held"]],
        "extra": result["extra"],
    }, sort_keys=True)


def merge(selected: list[dict]) -> dict:
    runs = []
    for cell in selected:
        found = []
        for _ in range(RUNS):
            found.append(cell["run"]())
        runs.append((cell, found))

    record_cells = {}
    identical_cells = 0
    for cell, found in runs:
        first = found[0]
        server_key = Counter((r["server"]["state"], r["server"]["held"]) for r in found)
        client_key = Counter((r["client"]["state"], r["client"]["held"]) for r in found)
        extra_key = Counter(signature(r) for r in found)
        identical = len(extra_key) == 1
        identical_cells += 1 if identical else 0
        entry = {
            "group": cell["group"],
            "stack": cell["stack"],
            "label": cell["label"],
            "trigger": cell["trigger"],
            "server": {"state": first["server"]["state"], "held": first["server"]["held"]},
            "client": {"state": first["client"]["state"], "held": first["client"]["held"]},
            "server_variants": {f"{state}|{held}": count
                                for (state, held), count in server_key.items()},
            "client_variants": {f"{state}|{held}": count
                                for (state, held), count in client_key.items()},
            "after": None if first["after"] is None else {
                "server": {"state": first["after"]["server"]["state"],
                           "held": first["after"]["server"]["held"]},
                "client": {"state": first["after"]["client"]["state"],
                           "held": first["after"]["client"]["held"]},
            },
            "extra": first["extra"],
            "extra_variants": dict(Counter(json.dumps(r["extra"], sort_keys=True)
                                           for r in found)),
            "runs": RUNS,
            "identical_runs": sum(1 for r in found if signature(r) == signature(first)),
        }
        record_cells[cell["name"]] = entry
        print(f"{cell['name']:26} server={entry['server']['state']:11} "
              f"held={str(entry['server']['held']):5} client={entry['client']['state']:11} "
              f"held={str(entry['client']['held']):5} identical={entry['identical_runs']}/{RUNS}"
              + (f" extra={entry['extra']}" if entry["extra"] else "")
              + (f" after={entry['after']}" if entry["after"] else ""))

    close_wait_cells = sum(
        1 for entry in record_cells.values()
        if "CLOSE_WAIT" in (entry["server"]["state"], entry["client"]["state"]))
    record = {
        "meta": {
            "cells": len(record_cells),
            "runs_each": RUNS,
            "runs_total": len(record_cells) * RUNS,
            "client_cells": len(record_cells) * 2,
            "settle_ms": int(harness.SETTLE_S * 1000),
            "handler_sleep_s": harness.HANDLER_SLEEP_S,
            "handler_close_after_s": harness.HANDLER_CLOSE_AFTER_S,
            "reset_bytes": harness.RESET_BYTES,
            "groups": cells.grouping(),
        },
        "cells": record_cells,
        "summary": {
            "identical_cells": identical_cells,
            "close_wait_cells": close_wait_cells,
        },
    }
    return record


def main() -> None:
    names = sys.argv[1:]
    selected = [cell for cell in cells.CELLS if not names or cell["name"] in names]
    OUT.parent.mkdir(exist_ok=True)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if (OUT.exists() and names) else None
    record = merge(selected)
    if previous:
        record["cells"] = {**previous["cells"], **record["cells"]}
        record["meta"]["cells"] = len(record["cells"])
        record["meta"]["runs_total"] = record["meta"]["cells"] * RUNS
        record["meta"]["client_cells"] = record["meta"]["cells"] * 2
    record["summary"] = {
        "identical_cells": sum(1 for entry in record["cells"].values()
                               if entry["identical_runs"] == RUNS),
        "close_wait_cells": sum(1 for entry in record["cells"].values()
                                if "CLOSE_WAIT" in (entry["server"]["state"],
                                                     entry["client"]["state"])),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}: {record['meta']['cells']} cells x {RUNS} runs = "
          f"{record['meta']['runs_total']} runs; identical cells "
          f"{record['summary']['identical_cells']}; CLOSE_WAIT cells "
          f"{record['summary']['close_wait_cells']}")


if __name__ == "__main__":
    main()
