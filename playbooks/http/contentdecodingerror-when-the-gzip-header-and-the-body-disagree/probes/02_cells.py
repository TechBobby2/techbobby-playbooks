"""Run every cell against every client, seven runs each, and record what came back.

    python3 probes/02_cells.py            # all cells x clients x 7 runs -> results/02_cells.json
    python3 probes/02_cells.py gzip_plain # only the named cells, merged into the record
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "02_cells.json"
sys.path.insert(0, str(HERE))

import cells  # noqa: E402
import clients  # noqa: E402
from server import WireServer  # noqa: E402

RUNS_EACH = 7


def compact(outcome: dict) -> dict:
    keep = ("ok", "status", "error_type", "error_message", "returncode", "body_len",
            "body_sha256_16", "matches_payload", "is_payload_prefix", "starts_gzip", "code")
    return {key: outcome[key] for key in keep}


def main() -> None:
    only = sys.argv[1:]
    specs = cells.build()
    chosen = [name for name in specs if not only or name in only]
    missing = [name for name in only if name not in specs]
    if missing:
        raise SystemExit(f"unknown cell(s): {missing}")

    wire = WireServer(specs)
    port = wire.start()
    base = f"http://127.0.0.1:{port}/c/"
    try:
        runs: dict[str, dict[str, list[dict]]] = {name: {c: [] for c in clients.CLIENTS}
                                                  for name in chosen}
        for _run in range(RUNS_EACH):
            for name in chosen:
                spec = specs[name]
                for client in clients.CLIENTS:
                    outcome = clients.run(client, f"{base}{client}/{name}",
                                          method=spec.get("method", "GET"))
                    outcome["code"] = clients.code(outcome, spec["wire_sha256"][:16],
                                                   spec["wire_len"])
                    runs[name][client].append(outcome)
        advertised = wire.advertised()
    finally:
        wire.stop()

    record_path = OUT
    if only and record_path.exists():
        payload = json.loads(record_path.read_text(encoding="utf-8"))
        payload.setdefault("cells", {})
    else:
        payload = {"cells": {}}
    payload["run_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    payload["meta"] = {
        "clients": list(clients.CLIENTS),
        "client_versions": clients.VERSIONS,
        "runs_each": RUNS_EACH,
        "cells": len(specs),
        "client_cells": len(specs) * len(clients.CLIENTS),
        "runs_total": len(specs) * len(clients.CLIENTS) * RUNS_EACH,
        "payload_len": len(cells.PAYLOAD),
        "payload_sha256_16": cells.payload_sha256()[:16],
        "port": port,
    }
    advertised = {key: value for key, value in advertised.items()}
    payload["accept_encoding"] = advertised
    if only:
        for name in chosen:
            payload["cells"].pop(name, None)

    identical_all = 0
    for name in chosen:
        spec = specs[name]
        cell_out = {}
        counts: dict[str, int] = {}
        for client in clients.CLIENTS:
            rows = runs[name][client]
            first = rows[0]
            key = ("ok", "status", "error_type", "error_message", "returncode", "body_len",
                   "body_sha256_16", "code")
            identical = all(tuple(row[k] for k in key) == tuple(first[k] for k in key)
                            for row in rows)
            identical_all += 1 if identical else 0
            codes = [row["code"] for row in rows]
            counts[first["code"]] = counts.get(first["code"], 0) + 1
            cell_out[client] = {
                "code": first["code"], "ok": first["ok"], "status": first["status"],
                "error_type": first["error_type"], "error_class": first["error_class"],
                "error_message": first["error_message"], "error_chain": first["error_chain"],
                "returncode": first["returncode"], "body_len": first["body_len"],
                "body_sha256_16": first["body_sha256_16"],
                "matches_payload": first["matches_payload"],
                "is_payload_prefix": first["is_payload_prefix"],
                "starts_gzip": first["starts_gzip"], "body_head": first["body_head"],
                "identical_runs": identical, "codes": codes, "runs": [compact(r) for r in rows],
            }
        payload["cells"][name] = {
            "group": spec["group"], "label": spec["label"], "status": spec["status"],
            "header": spec["header"], "framing": spec["framing"], "method": spec["method"],
            "chunk": spec["chunk"], "body_len": spec["body_len"],
            "body_sha256_16": spec["body_sha256"][:16], "wire_len": spec["wire_len"],
            "outcomes": cell_out, "counts": counts,
        }
    payload["summary"] = {
        "identical_client_cells": identical_all if not only else payload.get("summary", {}).get(
            "identical_client_cells", identical_all),
        "client_cells": len(specs) * len(clients.CLIENTS),
    }
    payload["cells"] = dict(sorted(payload["cells"].items()))
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"cells={len(chosen)} clients={len(clients.CLIENTS)} runs_each={RUNS_EACH} "
          f"total={len(chosen) * len(clients.CLIENTS) * RUNS_EACH} "
          f"identical={identical_all}/{len(chosen) * len(clients.CLIENTS)}")
    for name in chosen:
        row = payload["cells"][name]["counts"]
        print(f"  {name:22} {row}")
    for client, entry in sorted(advertised.items()):
        print(f"  accept-encoding {client:10} {entry['values']} requests={entry['requests']}")


if __name__ == "__main__":
    main()
