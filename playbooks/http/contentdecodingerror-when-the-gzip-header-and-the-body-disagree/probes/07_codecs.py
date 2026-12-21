"""The br and zstd cells with the decoder packages installed.

    PYTHONPATH=.extras python3 probes/07_codecs.py     # writes results/07_codecs.json

The main matrix (02_cells.py) records the no-decoder path: neither brotli nor zstandard is
installed for the interpreter that runs the matrix. This probe runs in an interpreter that
has brotli 1.2.1, zstandard 0.26.0 (httpx) and backports.zstd 1.9.0 (urllib3, and through
it requests, and aiohttp) on PYTHONPATH (work/article84/.extras) and asks the same six clients
the same questions about real br and zstd streams, a cut stream and a plain body under the
same headers.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "07_codecs.json"
sys.path.insert(0, str(HERE))

import brotli  # noqa: E402
import zstandard  # noqa: E402

import cells  # noqa: E402
import clients  # noqa: E402
from server import WireServer  # noqa: E402

RUNS_EACH = 7
PAYLOAD = cells.PAYLOAD
BR = brotli.compress(PAYLOAD)
ZSTD = zstandard.ZstdCompressor(level=3).compress(PAYLOAD)

CODEC_CELLS = [
    {"name": "br_ok", "header": "br", "body": BR,
     "label": "Content-Encoding: br over a valid brotli stream"},
    {"name": "br_half", "header": "br", "body": BR[: len(BR) // 2],
     "label": "Content-Encoding: br, brotli stream cut at half its length"},
    {"name": "br_plain", "header": "br", "body": PAYLOAD,
     "label": "Content-Encoding: br over a plain JSON body"},
    {"name": "zstd_ok", "header": "zstd", "body": ZSTD,
     "label": "Content-Encoding: zstd over a valid zstd frame"},
    {"name": "zstd_half", "header": "zstd", "body": ZSTD[: len(ZSTD) // 2],
     "label": "Content-Encoding: zstd, zstd frame cut at half its length"},
    {"name": "zstd_plain", "header": "zstd", "body": PAYLOAD,
     "label": "Content-Encoding: zstd over a plain JSON body"},
]


def compact(outcome: dict) -> dict:
    keep = ("ok", "status", "error_type", "error_message", "returncode", "body_len",
            "body_sha256_16", "matches_payload", "is_payload_prefix", "starts_gzip", "code")
    return {key: outcome[key] for key in keep}


def main() -> None:
    if importlib.util.find_spec("brotli") is None or importlib.util.find_spec("zstandard") is None:
        raise SystemExit("run this probe with the .extras directory on PYTHONPATH")
    specs = {}
    for spec in CODEC_CELLS:
        body = spec["body"]
        specs[spec["name"]] = {
            "name": spec["name"], "group": "codec", "label": spec["label"], "status": 200,
            "header": spec["header"], "framing": "length", "method": "GET", "chunk": 17,
            "body_len": len(body), "wire_len": len(body),
            "body_sha256": __import__("hashlib").sha256(body).hexdigest(),
            "wire_sha256": __import__("hashlib").sha256(body).hexdigest(),
            "body": body, "wire_body": body,
        }
    wire = WireServer(specs)
    port = wire.start()
    base = f"http://127.0.0.1:{port}/c/"
    try:
        runs = {name: {c: [] for c in clients.CLIENTS} for name in specs}
        for _run in range(RUNS_EACH):
            for name in specs:
                spec = specs[name]
                for client in clients.CLIENTS:
                    outcome = clients.run(client, f"{base}{client}/{name}")
                    outcome["code"] = clients.code(outcome, spec["wire_sha256"][:16],
                                                   spec["wire_len"])
                    runs[name][client].append(outcome)
        advertised = wire.advertised()
    finally:
        wire.stop()

    payload = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "meta": {
            "clients": list(clients.CLIENTS),
            "client_versions": clients.VERSIONS,
            "packages": {"brotli": importlib.metadata.version("brotli"),
                         "zstandard": importlib.metadata.version("zstandard"),
                         "backports.zstd": importlib.metadata.version("backports.zstd")},
            "extras_path": str(ROOT / ".extras"),
            "runs_each": RUNS_EACH,
            "cells": len(specs),
            "client_cells": len(specs) * len(clients.CLIENTS),
            "runs_total": len(specs) * len(clients.CLIENTS) * RUNS_EACH,
            "payload_len": len(PAYLOAD),
            "payload_sha256_16": cells.payload_sha256()[:16],
            "body_lengths": {name: spec["body_len"] for name, spec in specs.items()},
            "port": port,
        },
        "accept_encoding": advertised,
        "cells": {},
    }
    identical_all = 0
    for name in specs:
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
            "group": "codec", "label": spec["label"], "status": 200, "header": spec["header"],
            "body_len": spec["body_len"], "body_sha256_16": spec["body_sha256"][:16],
            "outcomes": cell_out, "counts": counts,
        }
    payload["summary"] = {"identical_client_cells": identical_all,
                          "client_cells": len(specs) * len(clients.CLIENTS)}
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"codec cells={len(specs)} runs={payload['meta']['runs_total']} "
          f"identical={identical_all}/{payload['summary']['client_cells']}")
    for name in specs:
        print(f"  {name:12} len={specs[name]['body_len']:3} {payload['cells'][name]['counts']}")
    for client, entry in sorted(advertised.items()):
        print(f"  accept-encoding {client:10} {entry['values']} requests={entry['requests']}")


if __name__ == "__main__":
    main()
