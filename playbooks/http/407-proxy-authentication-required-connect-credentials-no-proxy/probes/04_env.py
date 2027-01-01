#!/usr/bin/env python3
"""Experiment C: which proxy environment variables each client honours, five runs each."""
from __future__ import annotations

import json
import os
import pathlib
import queue
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_env.json"
CHILD = ROOT / "sandbox" / "client_child.py"
sys.path.insert(0, str(ROOT / "sandbox"))
import lab  # noqa: E402

CLIENTS = ["requests", "httpx", "urllib", "aiohttp", "curl"]
RUNS = 5
WORKERS = 4


def cases(http_origin: lab.Origin, https_origin: lab.Origin) -> list[dict]:
    port = http_origin.port
    return [
        {"name": "HTTP_PROXY_upper", "scheme": "http", "env": {"HTTP_PROXY": "A"}},
        {"name": "http_proxy_lower", "scheme": "http", "env": {"http_proxy": "A"}},
        {"name": "both_lower_wins", "scheme": "http",
         "env": {"http_proxy": "B", "HTTP_PROXY": "A"}},
        {"name": "upper_request_method", "scheme": "http",
         "env": {"HTTP_PROXY": "A", "REQUEST_METHOD": "GET"}},
        {"name": "lower_request_method", "scheme": "http",
         "env": {"http_proxy": "A", "REQUEST_METHOD": "GET"}},
        {"name": "ALL_PROXY_upper", "scheme": "http", "env": {"ALL_PROXY": "A"}},
        {"name": "all_proxy_lower", "scheme": "http", "env": {"all_proxy": "A"}},
        # The NO_PROXY cases set lower-case http_proxy: curl ignores upper-case HTTP_PROXY
        # (the HTTP_PROXY_upper case above), so an upper-case proxy variable would make
        # curl go direct regardless of the NO_PROXY entry being tested.
        {"name": "no_proxy_exact", "scheme": "http",
         "env": {"http_proxy": "A", "NO_PROXY": "127.0.0.1"}},
        {"name": "no_proxy_star", "scheme": "http",
         "env": {"http_proxy": "A", "NO_PROXY": "*"}},
        {"name": "no_proxy_cidr", "scheme": "http",
         "env": {"http_proxy": "A", "NO_PROXY": "127.0.0.0/8"}},
        {"name": "no_proxy_localhost", "scheme": "http",
         "env": {"http_proxy": "A", "NO_PROXY": "localhost"}},
        {"name": "no_proxy_suffix", "scheme": "http",
         "env": {"http_proxy": "A", "NO_PROXY": "0.0.1"}},
        {"name": "no_proxy_wrong_port", "scheme": "http",
         "env": {"http_proxy": "A", "NO_PROXY": "127.0.0.1:9"}},
        {"name": "no_proxy_right_port", "scheme": "http",
         "env": {"http_proxy": "A", "NO_PROXY": f"127.0.0.1:{port}"}},
        {"name": "lower_no_proxy_lower", "scheme": "http",
         "env": {"http_proxy": "A", "no_proxy": "127.0.0.1"}},
        {"name": "https_upper", "scheme": "https", "env": {"HTTPS_PROXY": "A"}},
        {"name": "https_lower", "scheme": "https", "env": {"https_proxy": "A"}},
        {"name": "https_http_only", "scheme": "https", "env": {"HTTP_PROXY": "A"}},
    ]


def one_run(client: str, url: str, env: dict, pair: tuple[lab.Proxy, lab.Proxy],
            mode: str = "env") -> dict:
    proxy_a, proxy_b = pair
    before_a, before_b = len(proxy_a.log), len(proxy_b.log)
    child_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                 "HOME": os.environ.get("HOME", "/tmp"),
                 "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    child_env.update(env)
    done = subprocess.run([sys.executable, str(CHILD), f"client={client}", f"mode={mode}",
                           f"url={url}"], capture_output=True, text=True, timeout=40,
                          env=child_env, cwd=str(ROOT / "sandbox"))
    if done.returncode != 0:
        raise SystemExit(f"{client}: exit {done.returncode} {done.stderr[-300:]}")
    result = json.loads(done.stdout.strip().splitlines()[-1])
    delta_a, delta_b = len(proxy_a.log) - before_a, len(proxy_b.log) - before_b
    via = "A" if delta_a else ("B" if delta_b else "direct")
    outcome = result.get("outcome")
    return {"via": via, "outcome": outcome, "status": result.get("status"),
            "exc_type": result.get("exc_type"), "rc": result.get("rc"),
            "proxy_requests": delta_a + delta_b}


def main() -> None:
    http = lab.Origin()
    https = lab.Origin(tls=True)
    case_list = cases(http, https)
    pairs: queue.Queue = queue.Queue()
    all_proxies = []
    for _ in range(WORKERS):
        pair = (lab.Proxy(None), lab.Proxy(None))
        all_proxies.extend(pair)
        pairs.put(pair)

    def task(item: tuple[str, str, int]) -> tuple[str, str, dict]:
        client, case_name, run_index = item
        case = next(c for c in case_list if c["name"] == case_name)
        origin = https if case["scheme"] == "https" else http
        url = origin.url("/x")
        pair = pairs.get()
        try:
            env = {}
            for key, value in case["env"].items():
                if value == "A":
                    env[key] = pair[0].url()
                elif value == "B":
                    env[key] = pair[1].url()
                else:
                    env[key] = value
            row = one_run(client, url, env, pair)
        finally:
            pairs.put(pair)
        row["ok"] = row["outcome"] == "status" and row.get("status") == 200
        return case_name, client, row

    tasks = [(client, case["name"], run)
             for case in case_list for client in CLIENTS for run in range(RUNS)]
    rows: dict[tuple[str, str], list[dict]] = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for case_name, client, row in pool.map(task, tasks):
            rows.setdefault((case_name, client), []).append(row)

    cells = {}
    order = []
    for case in case_list:
        for client in CLIENTS:
            key = f"{case['name']}|{client}"
            order.append(key)
            runs = rows[(case["name"], client)]
            vias = [run["via"] for run in runs]
            first = json.dumps({**runs[0], "via": vias[0]}, sort_keys=True)
            identical = sum(1 for run, via in zip(runs, vias)
                            if json.dumps({**run, "via": via}, sort_keys=True) == first)
            cells[key] = {"case": case["name"], "client": client, "via": runs[0]["via"],
                          "ok": all(run["ok"] for run in runs), "identical_runs": identical,
                          "vias": vias}
    summary = {
        "cases": len(case_list), "clients": len(CLIENTS), "runs_each": RUNS,
        "total_runs": len(tasks),
        "identical_cells": sum(1 for key in order if cells[key]["identical_runs"] == RUNS),
        "ok_cells": sum(1 for key in order if cells[key]["ok"]),
        "proxied_cells": sum(1 for key in order if cells[key]["via"] != "direct"),
        "direct_cells": sum(1 for key in order if cells[key]["via"] == "direct"),
    }
    record = {"meta": {"runs_each": RUNS, "clients": CLIENTS,
                       "case_names": [case["name"] for case in case_list]},
              "order": order, "cells": cells, "summary": summary}

    # aiohttp with trust_env=True: same five proxy variables, separate block.
    trust_cases = ["HTTP_PROXY_upper", "ALL_PROXY_upper", "all_proxy_lower", "no_proxy_exact",
                   "no_proxy_cidr", "no_proxy_right_port", "no_proxy_wrong_port", "https_upper"]
    trust_cells = {}
    pair = (lab.Proxy(None), lab.Proxy(None))
    all_proxies.extend(pair)
    trust_runs = 0
    for case_name in trust_cases:
        case = next(c for c in case_list if c["name"] == case_name)
        origin = https if case["scheme"] == "https" else http
        rows_here = []
        for _ in range(RUNS):
            env = {}
            for key, value in case["env"].items():
                if value == "A":
                    env[key] = pair[0].url()
                elif value == "B":
                    env[key] = pair[1].url()
                else:
                    env[key] = value
            row = one_run("aiohttp", origin.url("/x"), env, pair, mode="env_trust")
            row["ok"] = row["outcome"] == "status" and row.get("status") == 200
            rows_here.append(row)
            trust_runs += 1
        vias = [row["via"] for row in rows_here]
        first = json.dumps({**rows_here[0], "via": vias[0]}, sort_keys=True)
        trust_cells[case_name] = {
            "via": rows_here[0]["via"], "ok": all(row["ok"] for row in rows_here),
            "identical_runs": sum(1 for row, via in zip(rows_here, vias)
                                  if json.dumps({**row, "via": via}, sort_keys=True) == first)}
    record["trust_env"] = {"cases": trust_cases, "cells": trust_cells,
                           "runs_each": RUNS, "total_runs": trust_runs}

    # requests.Session.proxies against http_proxy: one case, five fresh processes.
    # Env A is set through HTTP_PROXY and http_proxy; the session names B in session.proxies.
    sess_pair = (lab.Proxy(None), lab.Proxy(None))
    all_proxies.extend(sess_pair)
    sess_runs = []
    for _ in range(RUNS):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "HOME": os.environ.get("HOME", "/tmp"),
               "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC",
               "HTTP_PROXY": sess_pair[0].url(), "http_proxy": sess_pair[0].url()}
        before_a, before_b = len(sess_pair[0].log), len(sess_pair[1].log)
        done = subprocess.run([sys.executable, str(CHILD), "client=requests",
                               "mode=session_env", f"url={http.url('/x')}",
                               f"proxy={sess_pair[1].url()}"], capture_output=True, text=True,
                              timeout=40, env=env, cwd=str(ROOT / "sandbox"))
        if done.returncode != 0:
            raise SystemExit(f"session_env: exit {done.returncode} {done.stderr[-300:]}")
        result = json.loads(done.stdout.strip().splitlines()[-1])
        delta_a, delta_b = len(sess_pair[0].log) - before_a, len(sess_pair[1].log) - before_b
        sess_runs.append({"via": "A" if delta_a else ("B" if delta_b else "direct"),
                          "env_requests": delta_a, "session_requests": delta_b,
                          "status": result.get("status"), "outcome": result.get("outcome")})
    first = json.dumps(sess_runs[0], sort_keys=True)
    record["session_proxies"] = {
        "case": "session_proxies_vs_env", "cases": 1, "env_proxy": "A", "session_proxy": "B",
        "runs_each": RUNS, "total_runs": len(sess_runs),
        "identical_runs": sum(1 for run in sess_runs if json.dumps(run, sort_keys=True) == first),
        "via": sess_runs[0]["via"], "env_requests": sess_runs[0]["env_requests"],
        "session_requests": sess_runs[0]["session_requests"],
        "status": sess_runs[0]["status"], "ok": all(run["status"] == 200 for run in sess_runs),
        "env_wins": sum(1 for run in sess_runs if run["via"] == "A"),
        "session_wins": sum(1 for run in sess_runs if run["via"] == "B"),
        "runs": sess_runs,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print("aiohttp trust_env=True:", json.dumps(trust_cells))
    print("requests session.proxies vs env:", json.dumps(record["session_proxies"]["via"]),
          record["session_proxies"]["env_wins"], "of", record["session_proxies"]["total_runs"])
    for proxy in all_proxies:
        proxy.close()
    http.close()
    https.close()
    for case in case_list:
        name = case["name"]
        line = "  ".join(f"{client}:{cells[name + '|' + client]['via']:>6}"
                         for client in CLIENTS)
        print(f"{name:24} {line}")


if __name__ == "__main__":
    try:
        main()
    finally:
        pass
