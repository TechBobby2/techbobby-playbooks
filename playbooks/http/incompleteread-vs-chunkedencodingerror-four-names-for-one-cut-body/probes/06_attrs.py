"""What each reader keeps, and where a stack keeps the count, one row at a time.

  * on the two cut framings, how many bytes can the caller still obtain, and from which evidence
    (the pieces the reader yielded, a ``.partial`` attribute, or the message text)?
  * does http.client's chunked ``IncompleteRead`` keep the bytes on the exception it raises or on
    the one chained under it?
  * does the urllib3 ``IncompleteRead`` inside a requests chain carry ``.partial`` as an int, as
    bytes, or not at all?

Every count is produced by the shipped module (``truncation.partial_count``), so the table in
the byte counts and the classifier cannot disagree.
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

import clients  # noqa: E402
import truncation  # noqa: E402
from truncserver import Origin  # noqa: E402

ENDINGS = ["cl_short_fin", "chunk_mid_fin", "chunk_bad_size"]
OUT = HERE.parent / "results" / "06_attrs.json"


def chain_rows(exc: BaseException) -> list[dict]:
    rows = []
    seen = set()
    current = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        raw = getattr(current, "partial", None)
        rows.append({
            "class": f"{type(current).__module__}.{type(current).__name__}",
            "message": str(current)[:200],
            "has_partial": hasattr(current, "partial"),
            "partial_type": type(raw).__name__ if hasattr(current, "partial") else None,
            "partial_value": (len(raw) if isinstance(raw, (bytes, bytearray))
                              else raw if hasattr(current, "partial") else None),
            "expected": (getattr(current, "expected", None)
                         if isinstance(getattr(current, "expected", None), int) else None),
        })
        current = current.__cause__ or current.__context__
    return rows


def one(base: str, ending: str, reader: str) -> dict:
    """One call, with everything the record needs about the bytes it kept."""
    clients.RECENT.clear()
    row = clients.CLIENTS[reader](base, ending)
    exc = clients.RECENT[-1] if clients.RECENT else None
    received = row.get("received")
    if row["outcome"] == "ok":
        return {"outcome": "ok", "received": received}
    detail = {"outcome": "raised", "received": received}
    if exc is not None:
        count, where = truncation.partial_count(exc)
        verdict = truncation.classify(exc)
        detail.update({"chain": chain_rows(exc), "partial": count, "where": where,
                       "kind": verdict.kind, "counted_by": verdict.counted_by})
    else:
        detail.update({"chain": row["chain"], "partial": None, "where": None})
    return detail


def main() -> None:
    rows: dict[str, dict] = {}
    calls = 0
    with Origin() as origin:
        for ending in ENDINGS:
            for reader in clients.CLIENTS:
                rows[f"{ending}|{reader}"] = one(origin.base, ending, reader)
                calls += 1
    OUT.write_text(json.dumps({"endings": ENDINGS, "rows": rows, "calls": calls},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for key, row in rows.items():
        print(f"{key:34} {row['outcome']:7} got={row['received']} "
              f"partial={row.get('partial')} where={row.get('where')} "
              f"counted_by={row.get('counted_by')}")


if __name__ == "__main__":
    main()
