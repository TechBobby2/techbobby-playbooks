"""The two quick-fix snippets, the five shell checks and the hopscope.py CLI."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
RESULTS = ROOT / "results"

BEFORE_LAST = "requests.exceptions.TooManyRedirects: Exceeded 5 redirects."
AFTER = "200 200 ok"
COMMENT = "# no TLS locally, so Location is http:// here; in production it is https://"


def _run(args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True,
                          timeout=60, cwd=SANDBOX)


def test_snippets_differ_from_line_8_only():
    before = (SANDBOX / "snippet_before.py").read_text(encoding="utf-8").splitlines()
    after = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8").splitlines()
    assert len(before) == 32 and len(after) == 32
    assert before[:7] == after[:7]
    assert before[8:] == after[8:]
    assert before[7].strip() == 'proto = "http"'
    assert after[7].strip() == 'proto = self.headers.get("X-Forwarded-Proto", "http")'
    assert before[10].strip() == COMMENT and after[10].strip() == COMMENT


def test_snippets_run_as_scripts():
    before = _run(["snippet_before.py"])
    assert before.returncode == 1
    assert before.stdout.strip() == ""
    assert before.stderr.strip().splitlines()[-1] == BEFORE_LAST
    after = _run(["snippet_after.py"])
    assert after.returncode == 0 and after.stderr == ""
    assert after.stdout.strip() == AFTER


def test_quickfix_record():
    record = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
    assert record["meta"] == {"commands": 5, "runs_each": 5}
    outputs = [row["stdout"] for row in record["commands"]]
    assert outputs[:4] == ["30", "20", "10", "10 4"]
    assert outputs[4].startswith('{"client": "curl", "limit": 50')
    for row in record["commands"]:
        assert row["returncode"] == 0 and row["identical_runs"] == 5, row["index"]
    snippets = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
    meta = snippets["meta"]
    assert meta["total_lines"] == 32 and meta["diff_lines"] == [8]
    assert meta["compare"] == {"before": 'proto = "http"',
                               "after": 'proto = self.headers.get("X-Forwarded-Proto", "http")'}
    assert snippets["files"]["before"]["returncode"] == 1
    assert snippets["files"]["before"]["stderr_last"] == BEFORE_LAST
    assert snippets["files"]["after"]["returncode"] == 0
    assert snippets["files"]["after"]["stdout"] == AFTER
    assert snippets["files"]["before"]["identical_runs"] == 5
    assert snippets["files"]["after"]["identical_runs"] == 5


def test_hopscope_cli_matches_the_record():
    samples = _run(["hopscope.py"])
    assert samples.returncode == 0
    lines = samples.stdout.strip().splitlines()
    assert len(lines) == 4
    assert lines[0].startswith("requests limit 30")
    assert lines[2].startswith("curl     limit 50")
    over = _run(["hopscope.py", "--text", "requests.exceptions.TooManyRedirects: "
                 "Exceeded 30 redirects.", "--redirects", "31"])
    assert over.returncode == 0
    assert over.stdout.strip() == "requests limit 30 largest chain 30: over-cap"
    custom = _run(["hopscope.py", "--text", BEFORE_LAST, "--redirects", "6"])
    assert custom.stdout.strip() == "requests limit 5 largest chain 30: over-cap"
    assert _run(["hopscope.py", "--text", "requests.exceptions.TooManyRedirects: Exceeded "
                 "5 redirects.", "--redirects", "5"]).stdout.strip().endswith(": within")
    code = _run(["hopscope.py", "--code", "307", "--json"])
    assert json.loads(code.stdout) == {"code": 307, "next_method_from_POST": "POST",
                                        "body_kept": True}
    assert _run(["hopscope.py", "--exit-code", "47", "--json"]).returncode == 0
    assert _run(["hopscope.py", "--exit-code", "46"]).returncode == 2
    assert _run(["hopscope.py", "--code", "304"]).returncode == 2
    assert _run(["hopscope.py", "--text", "boom"]).returncode == 2


def test_hopscope_cli_accepts_limit_zero():
    zero = "curl: (47) Maximum (0) redirects followed"
    within = _run(["hopscope.py", "--text", zero, "--redirects", "0"])
    assert within.returncode == 0
    assert within.stdout.strip() == "curl limit 0 largest chain 50: within"
    over = _run(["hopscope.py", "--text", zero, "--redirects", "1", "--json"])
    assert over.returncode == 0
    payload = json.loads(over.stdout)
    assert payload["limit"] == 0 and payload["redirects"] == 1
    assert payload["gate"] == "over-cap" and payload["exit_code"] == 47
