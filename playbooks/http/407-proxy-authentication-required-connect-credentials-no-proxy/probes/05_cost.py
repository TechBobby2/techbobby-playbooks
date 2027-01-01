#!/usr/bin/env python3
"""Experiment D: what the proxy hop costs — five layouts, five runs, 100 requests each."""
from __future__ import annotations

import json
import pathlib
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "05_cost.json"
sys.path.insert(0, str(ROOT / "sandbox"))
import lab  # noqa: E402

import requests  # noqa: E402
import urllib3  # noqa: E402

urllib3.disable_warnings()

LAYOUTS = ["direct_http", "proxy_http_keepalive", "direct_https", "direct_https_per_request",
           "proxy_https_keepalive", "proxy_https_per_request"]
REPS = 5
CALLS = 100


def timed(layout: str, url: str, proxy: lab.Proxy | None) -> tuple[float, int]:
    start = time.perf_counter()
    before = len(proxy.log) if proxy else 0
    if layout == "proxy_http_keepalive":
        with requests.Session() as session:
            session.proxies = {"http": proxy.url()}
            for _ in range(CALLS):
                response = session.get(url, timeout=10)
                response.raise_for_status()
    elif layout == "proxy_https_keepalive":
        with requests.Session() as session:
            session.proxies = {"https": proxy.url()}
            for _ in range(CALLS):
                response = session.get(url, timeout=10, verify=False)
                response.raise_for_status()
    elif layout == "proxy_https_per_request":
        for _ in range(CALLS):
            response = requests.get(url, proxies={"https": proxy.url()}, timeout=10, verify=False)
            response.raise_for_status()
    elif layout == "direct_https_per_request":
        # Control for the tunnel: no proxy, but a fresh session and TLS handshake per call.
        for _ in range(CALLS):
            response = requests.get(url, timeout=10, verify=False)
            response.raise_for_status()
    elif layout == "direct_http":
        with requests.Session() as session:
            for _ in range(CALLS):
                response = session.get(url, timeout=10)
                response.raise_for_status()
    else:
        with requests.Session() as session:
            for _ in range(CALLS):
                response = session.get(url, timeout=10, verify=False)
                response.raise_for_status()
    elapsed = (time.perf_counter() - start) * 1000.0
    seen = (len(proxy.log) - before) if proxy else 0
    return elapsed / CALLS, seen


def main() -> None:
    http = lab.Origin()
    https = lab.Origin(tls=True)
    proxy = lab.Proxy(None)
    rows = {}
    logs = {}
    try:
        for warm in range(3):
            timed("direct_http", http.url("/x"), None)
        for layout in LAYOUTS:
            url = https.url("/x") if "https" in layout else http.url("/x")
            use_proxy = proxy if "proxy" in layout else None
            per_request = []
            connections = []
            for _ in range(REPS):
                if use_proxy:
                    use_proxy.log.clear()
                ms, seen = timed(layout, url, use_proxy)
                per_request.append(ms)
                connections.append(seen)
                logs.setdefault(layout, []).append(seen)
            rows[layout] = {
                "calls": CALLS, "reps": REPS, "url_scheme": "https" if "https" in layout else "http",
                "median_ms": round(statistics.median(per_request), 3),
                "min_ms": round(min(per_request), 3),
                "max_ms": round(max(per_request), 3),
                "requests_to_proxy": connections[0],
                "proxy_requests_identical": len(set(connections)) == 1,
                "runs": [round(value, 3) for value in per_request],
            }
            print(f"{layout:26} median {rows[layout]['median_ms']:.3f} ms "
                  f"({rows[layout]['min_ms']:.3f}-{rows[layout]['max_ms']:.3f}) "
                  f"proxy sees {connections}")
    finally:
        proxy.close()
        http.close()
        https.close()
    summary = {
        "layouts": len(LAYOUTS), "reps": REPS, "calls": CALLS,
        "total_requests": len(LAYOUTS) * REPS * CALLS,
        "direct_http_ms": rows["direct_http"]["median_ms"],
        "proxy_http_ms": rows["proxy_http_keepalive"]["median_ms"],
        "direct_https_ms": rows["direct_https"]["median_ms"],
        "direct_https_per_request_ms": rows["direct_https_per_request"]["median_ms"],
        "proxy_https_ms": rows["proxy_https_keepalive"]["median_ms"],
        "proxy_https_per_request_ms": rows["proxy_https_per_request"]["median_ms"],
        "connect_keepalive": rows["proxy_https_keepalive"]["requests_to_proxy"],
        "connect_per_request": rows["proxy_https_per_request"]["requests_to_proxy"],
        "proxy_http_entries": rows["proxy_http_keepalive"]["requests_to_proxy"],
    }
    record = {"meta": {"reps": REPS, "calls": CALLS}, "order": LAYOUTS, "rows": rows,
              "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
