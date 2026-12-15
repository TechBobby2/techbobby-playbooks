"""The ending table itself, written down as a record so the figure can be drawn from a file.

Each row carries both numbers the guard in ``closer.logged`` separates: the code nginx imposes
when nothing of the response has been written, and the status the log keeps once a byte has.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

from closer import ENDINGS, KEPT, logged

from measure import write


def main() -> None:
    rows = []
    for row in ENDINGS.values():
        rows.append({"phase": row.phase, "event": row.event, "status": row.status,
                     "keeps": row.keeps,
                     "logged": logged(row, 1 if row.keeps else 0,
                                      KEPT if row.keeps else None),
                     "message": row.message, "label": row.label})
    phases = []
    for row in rows:
        if row["phase"] not in phases:
            phases.append(row["phase"])
    events = []
    for row in rows:
        if row["event"] not in events:
            events.append(row["event"])
    print(f"{len(rows)} rows, {len(phases)} phases, {len(events)} events, "
          f"{sum(1 for row in rows if row['keeps'])} keeping their status")
    write("12_table", {"rows": rows, "phases": phases, "events": events, "kept": KEPT})


if __name__ == "__main__":
    main()
