"""Build the result-code catalogue from the matrix: which codes these 26 states produced.

    python3 probes/03_codes.py      # reads results/02_matrix.json -> results/03_codes.json
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
if str(ROOT / "sandbox") not in sys.path:
    sys.path.insert(0, str(ROOT / "sandbox"))
import sqlguard  # noqa: E402

FAMILY = [
    (8, "SQLITE_READONLY"),
    (264, "SQLITE_READONLY_RECOVERY"),
    (520, "SQLITE_READONLY_CANTLOCK"),
    (776, "SQLITE_READONLY_ROLLBACK"),
    (1032, "SQLITE_READONLY_DBMOVED"),
    (1288, "SQLITE_READONLY_CANTINIT"),
    (1544, "SQLITE_READONLY_DIRECTORY"),
]
OTHER = [(5, "SQLITE_BUSY"), (14, "SQLITE_CANTOPEN"), (26, "SQLITE_NOTADB")]


def main() -> None:
    matrix = json.loads((RESULTS / "02_matrix.json").read_text(encoding="utf-8"))
    cells = matrix["cells"]
    seen: dict[str, dict] = {}
    for key, cell in cells.items():
        for step in ("connect", "read", "write"):
            outcome = cell.get(step)
            if outcome is None or outcome.get("ok"):
                continue
            name = outcome.get("sqlite_errorname")
            entry = seen.setdefault(name, {"name": name, "code": outcome.get("sqlite_errorcode"),
                                           "message": outcome.get("error_message"),
                                           "steps": [], "conditions": []})
            label = f"{key}:{step}"
            if label not in entry["steps"]:
                entry["steps"].append(label)
            if key not in entry["conditions"]:
                entry["conditions"].append(key)
    family = []
    for code, name in FAMILY:
        entry = seen.get(name, {})
        family.append({"code": code, "name": name, "observed": bool(entry),
                       "conditions": entry.get("conditions", []),
                       "steps": entry.get("steps", []),
                       "meaning": sqlguard.READONLY_FAMILY[code][1]})
    other = []
    for code, name in OTHER:
        entry = seen.get(name, {})
        other.append({"code": code, "name": name, "observed": bool(entry),
                      "conditions": entry.get("conditions", []),
                      "steps": entry.get("steps", [])})
    payload = {"meta": {"conditions": len(cells), "observed_codes": len(seen),
                        "family_total": len(FAMILY), "family_observed": sum(
                            1 for row in family if row["observed"])},
               "observed": seen, "family": family, "other": other}
    out = RESULTS / "03_codes.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, entry in seen.items():
        print(f"{entry['code']:5} {name:28} {len(entry['conditions']):2} conditions  "
              f"{entry['message']!r}")
    print(f"observed codes: {len(seen)}; readonly family observed "
          f"{payload['meta']['family_observed']}/{len(FAMILY)}")


if __name__ == "__main__":
    main()
