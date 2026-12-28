"""The recorded results agree with each other and with the article's tables."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def load(name):
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_caps_edges():
    caps = load("02_caps")["clients"]
    assert caps["urllib"]["cap"] == 10 and caps["urllib"]["fail_at"] == 11
    assert caps["requests"]["cap"] == 30 and caps["requests"]["fail_at"] == 31
    assert caps["httpx"]["cap"] == 20 and caps["httpx"]["fail_at"] == 21
    assert caps["aiohttp"]["cap"] == 9 and caps["aiohttp"]["fail_at"] == 10
    assert caps["curl"]["cap"] == 50 and caps["curl"]["fail_at"] == 51
    assert caps["chromium"]["cap"] == 19 and caps["chromium"]["fail_at"] == 20


def test_caps_five_of_five():
    caps = load("02_caps")["clients"]
    for name, cell in caps.items():
        assert cell["at_cap_summary"]["identical"] == 5, name
        assert cell["at_fail_summary"]["identical"] == 5, name
        assert cell["loop_summary"]["identical"] == 5, name


def test_caps_custom():
    custom = load("02_caps")["custom"]
    assert custom["aiohttp"] == {"limit": 3, "cap": 2, "fail_at": 3}
    assert custom["requests"]["cap"] == 5


def test_messages_identical():
    errors = load("03_messages")["errors"]
    for name, row in errors.items():
        assert row["identical_runs"] == 5, name


def test_method_matrix():
    post = load("04_methods")["post"]
    for client in ("requests", "httpx", "aiohttp", "curl", "chromium"):
        for code in ("301", "302", "303"):
            assert post[client][code]["method"] == "GET"
            assert post[client][code]["body"] == ""
        for code in ("307", "308"):
            assert post[client][code]["method"] == "POST"
            assert post[client][code]["body"] == "a=1"
    assert post["urllib"]["307"]["ok"] is False
    assert post["urllib"]["308"]["ok"] is False
    assert load("04_methods")["get"]["all_ok"] is True


def test_header_matrix():
    cells = load("05_headers")["cells"]
    for client in ("requests", "httpx", "aiohttp", "curl"):
        assert cells[client]["other_port"]["authorization_present"] is False
        assert cells[client]["other_host"]["authorization_present"] is False
    assert cells["urllib"]["other_port"]["authorization_present"] is True
    assert cells["requests"]["same_port"]["authorization_present"] is True
    assert cells["requests"]["same_port"]["cookie_present"] is False


def test_browser_cache():
    cells = load("06_browser_cache")["cells"]
    assert cells["301"]["cached"] is True
    assert cells["308"]["cached"] is True
    for name in ("302", "303", "307", "301_no_store", "301_max_age_0"):
        assert cells[name]["cached"] is False, name
    for name, row in cells.items():
        assert row["identical"] == 5, name


def test_timing_shape():
    timing = load("07_timing")
    assert timing["meta"]["runs_total"] == 125
    assert len(timing["cells"]) == 5
    for name, cell in timing["cells"].items():
        assert cell["count"] == 25, name
        assert cell["min_ms"] <= cell["median_ms"] <= cell["max_ms"], name


def test_sources_all_verified():
    record = load("06_sources")
    assert record["missing"] == []
    assert record["verified"] == record["total"] == 38
    assert record["docs_total"] == 17 and record["source_total"] == 21


def test_timing_cause_connections():
    record = load("09_timing_cause")
    connections = record["connections"]
    assert connections["urllib"]["connections"] == 9
    assert connections["urllib"]["connection_headers"] == ["close"]
    for client in ("requests", "httpx", "aiohttp", "curl"):
        assert connections[client]["connections"] == 1, client
        assert connections[client]["requests"] == 9, client
        cell = record["chain8"][client]
        assert cell["nodelay"]["median_ms"] < cell["default"]["median_ms"] / 4, client
    urllib = record["chain8"]["urllib"]
    assert urllib["nodelay"]["median_ms"] < urllib["default"]["median_ms"] * 2
    assert record["body_wait"]["hop1"]["body_median_ms"] > 20
    assert record["body_wait"]["hop0"]["body_median_ms"] < 1
    assert record["body_wait"]["hop1_nodelay"]["body_median_ms"] < 1
    curve = record["hop_curve"]["requests"]
    assert curve["0"] < 5 and curve["1"] > 20


def test_cookie_jar_cross_port():
    cells = load("10_cookie_jar")["cells"]
    for client in ("requests", "httpx", "urllib", "curl", "aiohttp_unsafe"):
        assert cells[client]["same_port"]["cookie_present"] is True, client
        assert cells[client]["other_port"]["cookie_present"] is True, client
        assert cells[client]["other_port"]["identical"] == 5, client
    assert cells["aiohttp_default"]["same_port"]["cookie_present"] is False
    assert cells["aiohttp_default"]["other_port"]["cookie_present"] is False


def test_module_records():
    module = load("07_module")
    assert module["classify"]["urllib"] == "urllib"
    assert module["parsed"]["curl"]["exit_code"] == 47
    assert module["cli"]["bad_text"]["returncode"] == 2
    assert module["cli"]["bad_code"]["returncode"] == 2
    assert module["followable"]["301_location"] is True
    assert module["followable"]["301_no_location"] is False
    assert module["followable"]["304"] is False


def test_quickfix_snippets():
    snippets = load("10_snippets")
    assert snippets["files"]["before"]["returncode"] == 1
    assert snippets["files"]["before"]["stderr_last"] == (
        "requests.exceptions.TooManyRedirects: Exceeded 5 redirects.")
    assert snippets["files"]["after"]["returncode"] == 0
    assert snippets["files"]["after"]["stdout"] == "200 200 ok"
    assert snippets["meta"]["diff_lines"] == [8]


def test_quickfix_commands_are_five():
    record = load("08_quickfix")
    assert record["meta"]["commands"] == 5 == len(record["commands"])
    outputs = [row["stdout"] for row in record["commands"]]
    assert outputs[:4] == ["30", "20", "10", "10 4"]
    assert outputs[4].startswith('{"client": "curl", "limit": 50')
    for row in record["commands"]:
        assert row["returncode"] == 0 and row["identical_runs"] == 5, row["index"]


def test_quickfix_block_matches_commands():
    # The five shell checks as the page prints them: each command line followed by its output.
    rows = load("08_quickfix")["commands"]

    def shown(args):
        return " ".join(f'"{arg}"' if (any(char.isspace() for char in arg) or '"' in arg) else arg
                        for arg in args)

    lines = []
    for row in rows:
        lines.append("$ " + shown(row["args"]))
        lines.extend(row["stdout"].splitlines())
    assert sum(1 for line in lines if line.startswith("$ ")) == 5
    assert lines[0] == '$ python3 -c "import requests; print(requests.models.DEFAULT_REDIRECT_LIMIT)"'
    assert lines[-1] == ('{"client": "curl", "limit": 50, "largest_chain": 50, "exit_code": 47, '
                        '"gate": "unknown", "action": "count the hops with curl -L -w '
                        '%{num_redirects}; then rerun with --redirects"}')
    for row in rows:
        assert row["stdout"].splitlines()[0] in lines, row["index"]
    assert "30" in lines and "20" in lines and "10" in lines and "10 4" in lines
