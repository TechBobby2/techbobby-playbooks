#!/usr/bin/env python3
"""How the static import graph compares with what each layout did at runtime."""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "07_graph.json"
sys.path.insert(0, str(ROOT / "sandbox"))

import importcycle  # noqa: E402
from cases import CASES  # noqa: E402

RESULTS = ROOT / "results"

SYNTHETIC = {
    "function_import_skipped": {
        "a.py": "def later():\n    from b import B\n    return B\n",
        "b.py": "from a import later\n",
    },
    "main_guard_skipped": {
        "a.py": "def A():\n    return 'A'\n\nif __name__ == '__main__':\n    from b import B\n",
        "b.py": "from a import A\n",
    },
    "type_checking_skipped": {
        "a.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from b import B\n",
        "b.py": "from a import x\n",
    },
    "try_block_counted": {
        "a.py": "try:\n    from b import B\nexcept ImportError:\n    B = None\n",
        "b.py": "from a import B\n",
    },
    "class_body_counted": {
        "a.py": "class K:\n    from b import B\n",
        "b.py": "from a import K\n",
    },
    "type_checking_else_counted": {
        "a.py": ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    pass\n"
                 "else:\n    from b import B\n"),
        "b.py": "from a import X\n",
    },
    "relative_package_cycle": {
        "pkg/__init__.py": "",
        "pkg/a.py": "from .b import B\n",
        "pkg/b.py": "from .a import A\n",
    },
}


def main() -> None:
    cases = json.loads((RESULTS / "02_cases.json").read_text(encoding="utf-8"))["cases"]
    rows = []
    for name in CASES:
        row = cases[name]
        graph = importcycle.build_graph(CASES[name]["files"])
        cycle = importcycle.find_cycle(graph)
        rows.append({
            "name": name,
            "failed": row["failed"],
            "kind": row["kind"],
            "circular": row["kind"] == "circular-import",
            "edges": sum(len(v) for v in graph.values()),
            "graph_cycle": bool(cycle),
            "cycle": " -> ".join(cycle) if cycle else "",
        })
    failed = [r for r in rows if r["failed"]]
    summary = {
        "cases": len(rows),
        "failed": len(failed),
        "circular": sum(1 for r in rows if r["circular"]),
        "graph_cycles": sum(1 for r in rows if r["graph_cycle"]),
        "failed_and_cycle": sum(1 for r in rows if r["failed"] and r["graph_cycle"]),
        "failed_no_cycle": sum(1 for r in rows if r["failed"] and not r["graph_cycle"]),
        "ok_and_cycle": sum(1 for r in rows if not r["failed"] and r["graph_cycle"]),
        "ok_no_cycle": sum(1 for r in rows if not r["failed"] and not r["graph_cycle"]),
    }
    synthetic = {}
    for name, files in SYNTHETIC.items():
        graph = importcycle.build_graph(files)
        cycle = importcycle.find_cycle(graph)
        synthetic[name] = {"graph": graph, "cycle": cycle,
                           "has_cycle": bool(cycle)}
    record = {"summary": summary, "rows": rows, "synthetic": synthetic}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for row in rows:
        print(f"  {row['name']:22} failed={str(row['failed']):5} cycle={str(row['graph_cycle']):5} "
              f"{row['cycle']}")
    print("synthetic:", {k: v["has_cycle"] for k, v in synthetic.items()})


if __name__ == "__main__":
    main()
