#!/usr/bin/env python3
"""Exercise importcycle.py against the recorded messages and fixtures, and record every result."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "06_module.json"
SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))

import importcycle  # noqa: E402
from cases import CASES  # noqa: E402

RESULTS = ROOT / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def cli(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, "importcycle.py", *args], cwd=SANDBOX,
                          capture_output=True, text=True, timeout=60)
    return {"args": args, "returncode": done.returncode, "stdout": done.stdout.strip(),
            "stderr": done.stderr.strip().splitlines()[-1] if done.stderr.strip() else "",
            "first": done.stdout.strip().splitlines()[0] if done.stdout.strip() else ""}


def main() -> None:
    cases = load("02_cases")["cases"]
    record: dict = {
        "constants": {"kinds": len(importcycle.KINDS), "samples": len(importcycle.SAMPLES),
                      "actions": len(importcycle.ACTIONS)},
        "classify": {}, "parsed": {}, "top_level": {}, "graphs": {},
        "explains": {}, "cli": {}, "edge_cases": {},
    }
    for name, row in cases.items():
        if row["failed"] and row["stderr_last"]:
            record["classify"][name] = importcycle.classify(row["stderr_last"])
            parsed = importcycle.parse_error(row["stderr_last"])
            record["parsed"][name] = {key: parsed[key] for key in
                                      ("kind", "exc", "name", "module", "partial", "path")}
        graph = importcycle.build_graph(CASES[name]["files"])
        record["graphs"][name] = {"graph": graph, "cycle": importcycle.find_cycle(graph)}
    record["classify"]["not_an_error"] = importcycle.classify("boom")

    for name, rel in (("from_cycle_a", "a.py"), ("from_cycle_a", "b.py"),
                      ("typing_fix", "a.py"), ("deferred_fix", "a.py"),
                      ("try_swallow", "a.py"), ("relative_from", "pkg/a.py"),
                      ("relative_from", "pkg/b.py"),
                      ("class_body_cycle", "a.py"),
                      ("type_checking_else_cycle", "a.py")):
        source = CASES[name]["files"][rel]
        module, is_package = importcycle.module_name(rel)
        record["top_level"][f"{name}:{rel}"] = importcycle.top_level_imports(
            source, module, is_package)

    explain_inputs = [
        ("from_cycle_a", "from_cycle_a"),
        ("attr_cycle", "attr_cycle"),
        ("pkg_init_from", "pkg_init_from"),
        ("relative_from", "relative_from"),
        ("shadow_random", "shadow_random"),
        ("shadow_json", "shadow_json"),
        ("shadow_email", "shadow_email"),
        ("missing_name", "missing_name"),
        ("missing_module", "missing_module"),
        ("importlib_cycle", "importlib_cycle"),
    ]
    for label, case_name in explain_inputs:
        if not cases[case_name]["stderr_last"]:
            raise SystemExit(f"explain input {label} has no recorded error line")
        text = cases[case_name]["stderr_last"]
        graph = record["graphs"][case_name]["graph"]
        out = importcycle.explain(text, graph)
        record["explains"][label] = out

    record["cli"] = {
        "no_args": cli([]),
        "text_json": cli(["--text", cases["from_cycle_a"]["stderr_last"], "--json"]),
        "text_plain": cli(["--text", cases["attr_cycle"]["stderr_last"]]),
        "graph_cycle": cli(["--graph", "demo/cycle"]),
        "graph_chain": cli(["--graph", "demo/chain"]),
        "graph_plain": cli(["--graph", "demo/plain"]),
        "graph_json": cli(["--graph", "demo/cycle", "--json"]),
        "bad_text": cli(["--text", "boom"]),
        "missing_dir": cli(["--graph", "no-such-folder"]),
        "text_and_graph": cli(["--text", cases["from_cycle_a"]["stderr_last"],
                               "--graph", "demo/cycle"]),
    }
    record["edge_cases"] = {
        "multiline": importcycle.parse_error(
            "Traceback (most recent call last):\n  File \"main.py\", line 1\n"
            + cases["from_cycle_a"]["stderr_last"]),
        "unknown_location": importcycle.parse_error(
            "ImportError: cannot import name 'X' from 'M' (unknown location)"),
        "submodule_attr": importcycle.parse_error(
            "AttributeError: cannot access submodule 'sub' of module 'pkg' "
            "(most likely due to a circular import)"),
        "plain_attr": importcycle.parse_error(
            "AttributeError: module 'a' has no attribute 'X'"),
        "classify_unknown": importcycle.classify("ValueError: nope"),
        "empty_text": importcycle.classify(""),
        "parenthesized_path": importcycle.parse_error(
            "ImportError: cannot import name 'A' from partially initialized module 'a' "
            "(most likely due to a circular import) (/tmp/job (1)/a.py)"),
        "package_shadow": importcycle.parse_error(
            "ModuleNotFoundError: No module named 'email.parser'; 'email' is not a package"),
        "mixed_errors": importcycle.parse_error(
            cases["from_cycle_a"]["stderr_last"] + "\n"
            + cases["missing_module"]["stderr_last"]),
        "explain_no_graph": importcycle.explain(cases["from_cycle_a"]["stderr_last"]),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("classify:", json.dumps(record["classify"], ensure_ascii=False))
    print("cli rc:", {key: row["returncode"] for key, row in record["cli"].items()})
    for key, row in record["cli"].items():
        print(f"  {key:15} rc={row['returncode']} out={row['first'][:70]!r} "
              f"err={row['stderr'][:50]!r}")


if __name__ == "__main__":
    main()
