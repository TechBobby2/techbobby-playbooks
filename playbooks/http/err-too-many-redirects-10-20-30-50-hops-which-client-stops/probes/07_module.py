#!/usr/bin/env python3
"""Exercise sandbox/hopscope.py: constants, parsers, method table, gates, explain(), CLI."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SANDBOX = ROOT / "sandbox"
OUT = ROOT / "results" / "07_module.json"
sys.path.insert(0, str(SANDBOX))
import hopscope  # noqa: E402

MESSAGES = json.loads((ROOT / "results" / "03_messages.json").read_text())["errors"]
SNIPPETS = json.loads((ROOT / "results" / "10_snippets.json").read_text())
CUSTOM_REQUESTS = SNIPPETS["files"]["before"]["stderr_last"]
AMBIGUOUS = ("requests.exceptions.TooManyRedirects: Exceeded 30 redirects.\n"
             "httpx.TooManyRedirects: Exceeded maximum allowed redirects.")


def message_of(client: str) -> str:
    row = MESSAGES[client]
    if client == "urllib":
        return "urllib.error.HTTPError: " + row["str"]
    if client == "curl":
        return row["stderr"]
    if client == "chromium":
        return row["first_line"]
    if client == "aiohttp":
        return row["str"]
    return f"{row['module']}.{row['name']}: {row['str']}"


def cli(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, "hopscope.py", *args], cwd=SANDBOX,
                          capture_output=True, text=True, timeout=30)
    return {"args": args, "returncode": done.returncode, "stdout": done.stdout.strip(),
            "stderr": done.stderr.strip()}


def main() -> None:
    real = {client: message_of(client) for client in MESSAGES}
    record = {"constants": {
        "clients": len(hopscope.LIMITS), "codes": len(hopscope.CODES),
        "samples": len(hopscope.SAMPLES), "patterns": len(hopscope.PATTERNS),
        "limits": hopscope.LIMITS, "largest_chain": hopscope.LARGEST_CHAIN,
    }}
    record["classify"] = {client: hopscope.classify(text) for client, text in real.items()}
    record["classify"]["unknown"] = hopscope.classify("connection reset by peer")
    record["classify_extra"] = {
        **{f"upper_{client}": hopscope.classify(text.upper())
           for client, text in real.items()},
        "curl_libcurl": hopscope.classify("curl: (47) Number of redirects hit maximum amount"),
        "requests_no_period": hopscope.classify("Exceeded 30 redirects"),
        "chromium_bare": hopscope.classify("ERR_TOO_MANY_REDIRECTS"),
    }
    record["followable"] = {
        "301_location": hopscope.followable(301),
        "307_location": hopscope.followable(307, True),
        "301_no_location": hopscope.followable(301, False),
        "302_no_location": hopscope.followable(302, False),
        "304": hopscope.followable(304),
        "300": hopscope.followable(300),
        "200": hopscope.followable(200),
    }
    record["parsed"] = {}
    for client, text in real.items():
        row = hopscope.parse_error(text)
        record["parsed"][client] = {"client": row["client"], "limit": row["limit"],
                                    "largest_chain": row["largest_chain"],
                                    "exit_code": row.get("exit_code", 0)}
    record["next_method"] = {}
    for code in hopscope.CODES:
        record["next_method"][str(code)] = {
            method: hopscope.next_method(code, method)
            for method in ("GET", "HEAD", "POST", "PUT", "DELETE")
        }
        record["next_method"][str(code)]["body_kept"] = hopscope.body_kept(code)
    gates = {}
    for client in hopscope.LIMITS:
        edge = hopscope.LARGEST_CHAIN[client]
        gates[client] = {"at_edge": hopscope.gate(client, edge),
                         "over_by_one": hopscope.gate(client, edge + 1),
                         "edge": edge}
    record["gates"] = gates
    explains = {
        "requests_31": (real["requests"], 31), "requests_30": (real["requests"], 30),
        "httpx_21": (real["httpx"], 21), "httpx_20": (real["httpx"], 20),
        "urllib_11": (real["urllib"], 11), "urllib_9": (real["urllib"], 9),
        "curl_51": (real["curl"], 51), "curl_50": (real["curl"], 50),
        "chromium_20": (real["chromium"], 20), "aiohttp_10": (real["aiohttp"], 10),
        "requests_5_hops6": (CUSTOM_REQUESTS, 6), "requests_5_hops5": (CUSTOM_REQUESTS, 5),
    }
    record["explains"] = {}
    for name, (text, hops) in explains.items():
        out = hopscope.explain(text, hops)
        record["explains"][name] = {k: out[k] for k in ("client", "limit", "largest_chain",
                                                        "redirects", "gate", "action")}
    record["edge_cases"] = {}
    for name, call in (
        ("next_method_200", lambda: hopscope.next_method(200, "POST")),
        ("next_method_lower", lambda: hopscope.next_method(303, "post")),
        ("next_method_304", lambda: hopscope.next_method(304, "POST")),
        ("body_kept_302", lambda: hopscope.body_kept(302)),
        ("body_kept_300", lambda: hopscope.body_kept(300)),
        ("gate_unknown_client", lambda: hopscope.gate("wget", 1)),
        ("gate_negative", lambda: hopscope.gate("requests", -1)),
        ("gate_limit_zero_curl_within", lambda: hopscope.gate("curl", 0, 0)),
        ("gate_limit_zero_curl_over", lambda: hopscope.gate("curl", 1, 0)),
        ("gate_limit_zero_requests_within", lambda: hopscope.gate("requests", 0, 0)),
        ("gate_limit_zero_aiohttp", lambda: hopscope.gate("aiohttp", 0, 0)),
        ("gate_negative_limit", lambda: hopscope.gate("curl", 0, -1)),
        ("parse_curl_zero", lambda: hopscope.parse_error(
            "curl: (47) Maximum (0) redirects followed")),
        ("parse_unknown", lambda: hopscope.parse_error("boom")),
        ("parse_ambiguous", lambda: hopscope.parse_error(AMBIGUOUS)),
        ("parse_chromium_bare", lambda: hopscope.parse_error("ERR_TOO_MANY_REDIRECTS")),
        ("parse_curl_libcurl", lambda: hopscope.parse_error(
            "curl: (47) Number of redirects hit maximum amount")),
        ("limit_unknown", lambda: hopscope.limit_of("wget")),
    ):
        try:
            record["edge_cases"][name] = {"value": call()}
        except ValueError as exc:
            record["edge_cases"][name] = {"error": str(exc)}
    record["cli"] = {}
    cli_cases = {
        "samples": [], "text_requests": ["--text", real["requests"], "--redirects", "31"],
        "text_httpx_json": ["--text", real["httpx"], "--json"],
        "client_requests_30": ["--client", "requests", "--redirects", "30"],
        "code_307": ["--code", "307", "--json"],
        "exit_47": ["--exit-code", "47", "--json"],
        "bad_text": ["--text", "boom"],
        "bad_code": ["--code", "200"],
        "bad_code_304": ["--code", "304"],
        "bad_exit": ["--exit-code", "46"],
        "text_upper": ["--text", real["requests"].upper(), "--json"],
        "text_custom_6": ["--text", CUSTOM_REQUESTS, "--redirects", "6"],
        "text_curl_zero_hops0": ["--text", "curl: (47) Maximum (0) redirects followed",
                                 "--redirects", "0"],
        "text_curl_zero_hops1": ["--text", "curl: (47) Maximum (0) redirects followed",
                                 "--redirects", "1", "--json"],
        "text_ambiguous": ["--text", AMBIGUOUS],
    }
    for name, args in cli_cases.items():
        record["cli"][name] = cli(args)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("classify:", record["classify"])
    print("gates:", gates)
    print("cli rc:", {k: v["returncode"] for k, v in record["cli"].items()})


if __name__ == "__main__":
    main()
