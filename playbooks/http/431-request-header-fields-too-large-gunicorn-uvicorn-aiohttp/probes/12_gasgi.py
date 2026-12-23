"""gunicorn 27.0.1's native ASGI worker (-k asgi): four sizes, the gunicorn flags, and refusals.

Writes results/12_gasgi.json: the default matrix (line, field, count, total; 7 runs each),
seven single-flag cells (limit-request-line / field_size / fields), and three refusal cells
(status line, reason phrase, body, connection).
"""
from __future__ import annotations

import collections
import json
import pathlib
import socket
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import common  # noqa: E402

RUNS = 7
PROFILE = "gunicorn_asgi"
HI = {"line": 200_000, "field": 1_000_000, "count": 20_000, "total": 2_000_000}
LO = {"line": 50, "field": 50, "count": 5, "total": 2000}

# name -> (extra gunicorn args, dimension, hi of the search)
TUNING = [
    ("asgi_line_100", ["--limit-request-line", "100"], "line", 100_000),
    ("asgi_line_8190", ["--limit-request-line", "8190"], "line", 100_000),
    ("asgi_line_0", ["--limit-request-line", "0"], "line", 1_200_000),
    ("asgi_field_16384", ["--limit-request-field_size", "16384"], "field", 100_000),
    ("asgi_field_0", ["--limit-request-field_size", "0"], "field", 100_000),
    ("asgi_fields_200", ["--limit-request-fields", "200"], "count", 5000),
    ("asgi_fields_0", ["--limit-request-fields", "0"], "count", 40_000),
]

# dimension -> request sent to see the refusal answer
REFUSALS = {"line": ("line", 5000), "field": ("field", 9000), "count": ("count", 130)}


def read_answer(sock: socket.socket, timeout: float = 3.0) -> bytes:
    sock.settimeout(timeout)
    data = b""
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
            head, sep, rest = data.partition(b"\r\n\r\n")
            if sep:
                parsed = common.parse_response(data)
                length = parsed["headers"].get("content-length")
                if length is not None and len(rest) >= int(length):
                    break
                if length is None:
                    break
    except (socket.timeout, OSError):
        pass
    return data


def refusal_once(port: int, builder: str, arg: int) -> dict:
    payload = common.BUILDERS[builder](arg)
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    try:
        try:
            sock.sendall(payload)
        except OSError:
            pass
        data = read_answer(sock)
        parsed = common.parse_response(data)
        body = parsed.pop("body")
        status_line = data.split(b"\r\n", 1)[0].decode("latin-1", "replace") if data else ""
        sock.settimeout(0.3)
        closed = False
        try:
            more = sock.recv(1)
            closed = (more == b"")
        except socket.timeout:
            closed = False
        except OSError:
            closed = True
        return {"status": parsed["status"], "reason": parsed["reason"],
                "status_line": status_line,
                "body_head": " ".join(body[:400].decode("latin-1", "replace").split()),
                "body_bytes": len(body),
                "connection_header": parsed["headers"].get("connection", "—"),
                "closed_after": closed}
    finally:
        sock.close()


def boundary_runs(port: int, dim: str, hi: int) -> dict:
    runs, statuses, capped = [], [], 0
    for _ in range(RUNS):
        found = common.search_boundary(port, dim, LO[dim], hi)
        runs.append(common.derived(dim, found["axis"]) if found["axis"] is not None else None)
        statuses.append(found["status"])
        capped += 1 if found.get("capped") else 0
    counts = collections.Counter(runs)
    boundary, freq = counts.most_common(1)[0]
    return {"runs": runs, "boundary": boundary, "identical_runs": freq,
            "first_reject_status": next((s for s in statuses if s is not None), None),
            "capped": capped == RUNS, "cap": hi}


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    cells: dict = {}
    tuning: dict = {}
    refusals: dict = {}
    with common.Server(PROFILE) as server:
        for dim in common.DIMENSIONS:
            cell = boundary_runs(server.port, dim, HI[dim])
            cells[f"{PROFILE}.{dim}"] = {"profile": PROFILE, "dimension": dim, **cell}
            print(f"{PROFILE:16s} {dim:5s} boundary={str(cell['boundary']):>9} "
                  f"runs={cell['runs']} status={cell['first_reject_status']} "
                  f"capped={cell['capped']}")
        for dim, (builder, arg) in REFUSALS.items():
            runs = [refusal_once(server.port, builder, arg) for _ in range(RUNS)]
            first = runs[0]
            identical = sum(1 for run in runs if run == first)
            refusals[f"{PROFILE}.{dim}"] = {"profile": PROFILE, "dimension": dim, **first,
                                            "identical_runs": identical}
            print(f"{PROFILE:16s} {dim:5s} status={first['status']} reason={first['reason']!r} "
                  f"conn={first['connection_header']!r} body={first['body_head'][:70]!r} "
                  f"same={identical}/{RUNS}")
    for name, extra, dim, hi in TUNING:
        with common.Server(PROFILE, extra=extra) as server:
            cell = boundary_runs(server.port, dim, hi)
            tuning[name] = {"change": " ".join(["-k asgi", *extra]), "dimension": dim,
                            "extra": extra, **cell}
            print(f"  {name:18s} {cell['boundary']} capped={cell['capped']} "
                  f"status={cell['first_reject_status']} same={cell['identical_runs']}/{RUNS}")
    record = {
        "meta": {"runs_each": RUNS, "profiles": 1, "dimensions": len(common.DIMENSIONS),
                 "cells": len(cells), "tuning_cells": len(tuning), "refusal_cells": len(refusals),
                 "worker": "gunicorn.workers.gasgi.ASGIWorker (-k asgi)",
                 "server_header": "gunicorn/asgi"},
        "cells": cells, "tuning": tuning, "refusals": refusals,
    }
    (RESULTS / "12_gasgi.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 12_gasgi.json")


if __name__ == "__main__":
    main()
