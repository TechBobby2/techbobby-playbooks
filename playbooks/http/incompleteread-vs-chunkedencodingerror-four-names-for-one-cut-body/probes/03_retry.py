"""What a configured retry policy actually does when the body is cut short."""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

import clients  # noqa: E402
from truncserver import Origin  # noqa: E402

OUT = HERE.parent / "results" / "03_retry.json"
CASES = ["cl_short_fin", "cl_short_rst", "cl_stall", "chunk_no_last_fin", "chunk_bad_size"]
# Every cell is called five times, the same count the matrix uses, so a cell that arrived twice
# once in five would be visible instead of hidden by a single lucky call.
RUNS = 5


def count(origin: Origin, ending: str, call, method: str) -> dict:
    target = f"/s/{ending}"
    runs = []
    for _ in range(RUNS):
        before = len(origin.arrivals_for(target))
        result = call(origin.base, ending, method)
        after = origin.arrivals_for(target)[before:]
        first = result.get("chain", [{}])[0]
        runs.append({
            "method": method,
            "arrivals": len(after),
            "arrival_methods": [row.method for row in after],
            "outcome": result["outcome"],
            "class": first.get("class"),
            "message": (first.get("message") or "")[:160],
            "elapsed_ms": round(result["elapsed_ms"], 1),
        })
    arrivals = [run["arrivals"] for run in runs]
    return {
        "method": method,
        "runs": RUNS,
        "arrivals": max(arrivals),
        "arrivals_runs": arrivals,
        "stable": len(set(arrivals)) == 1,
        "arrival_methods": runs[0]["arrival_methods"],
        "outcome": runs[0]["outcome"],
        "class": runs[0]["class"],
        "message": runs[0]["message"],
        "elapsed_ms": runs[0]["elapsed_ms"],
    }


def plain_requests(base: str, ending: str, method: str = "GET") -> dict:
    """The default session: no adapter retries configured."""
    import requests
    session = requests.Session()
    try:
        response = session.request(method, f"{base}/s/{ending}", timeout=1.0,
                                   data=b"field=value" if method == "POST" else None)
        return {"outcome": "ok", "status": response.status_code, "elapsed_ms": 0.0}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "chain": clients.chain(exc), "elapsed_ms": 0.0}
    finally:
        session.close()


def plain_httpx(base: str, ending: str, method: str = "GET") -> dict:
    import httpx
    try:
        with httpx.Client(timeout=1.0) as client:
            response = client.request(method, f"{base}/s/{ending}",
                                      content=b"field=value" if method == "POST" else None)
            return {"outcome": "ok", "status": response.status_code, "elapsed_ms": 0.0}
    except BaseException as exc:  # noqa: BLE001
        return {"outcome": "raised", "chain": clients.chain(exc), "elapsed_ms": 0.0}


def main() -> None:
    report: dict = {"cases": {}, "runs_each": RUNS,
                    "note": "arrivals are counted at the origin, not in the client"}
    with Origin() as origin:
        for ending in CASES:
            rows = {}
            for method in ("GET", "POST"):
                rows[f"requests default {method}"] = count(origin, ending, plain_requests, method)
                rows[f"requests Retry(total=2) {method}"] = count(
                    origin, ending, clients.requests_retried, method)
                rows[f"httpx default {method}"] = count(origin, ending, plain_httpx, method)
                rows[f"httpx retries=2 {method}"] = count(
                    origin, ending, clients.httpx_retried, method)
            report["cases"][ending] = rows
            print(f"== {ending}")
            for name, row in rows.items():
                print(f"  {name:34} arrivals={row['arrivals_runs']} {row['class']} "
                      f"{row['message'][:70]}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
