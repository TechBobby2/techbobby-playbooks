"""headroom.py agrees with every recorded boundary, and its CLI reports the over-limit case."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import headroom

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
MODULE = ROOT / "sandbox" / "headroom.py"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def sizes_with(dimension: str, value: int) -> dict:
    sizes = {"line": 16, "target": 1, "field": 8, "field_value": 0, "count": 2,
             "total": 4096}
    sizes[dimension] = value
    return sizes


def request_at(dimension: str, size: int) -> dict:
    """A GET request whose one growing dimension is exactly `size` bytes."""
    if dimension == "line":
        target = "/" + "a" * (size - (len("GET") + 3 + len("HTTP/1.1")))
        sizes = headroom.wire_sizes("GET", target, [("Host", "t")])
    elif dimension == "field":
        sizes = headroom.wire_sizes("GET", "/", [("Host", "t"), ("X-Test", "a" * (size - 8))])
    elif dimension == "count":
        headers = [("Host", "t")] + [(f"X{i}", "v") for i in range(size - 1)]
        sizes = headroom.wire_sizes("GET", "/", headers)
    else:
        raise KeyError(dimension)
    assert sizes[dimension] == size, (dimension, sizes, size)
    return sizes


def test_wire_sizes():
    sizes = headroom.wire_sizes("GET", "/items?x=1",
                                [("Host", "api.example.com"), ("X-A", "1")])
    assert sizes["line"] == 23
    assert sizes["target"] == 10
    assert sizes["field"] == 21
    assert sizes["field_value"] == 15
    assert sizes["count"] == 2
    assert sizes["total"] == 58


def test_limits_match_the_default_matrix():
    cells = load("02_defaults")["cells"]
    asgi = load("12_gasgi")["cells"]
    for profile, limits in headroom.LIMITS.items():
        if profile == "uvicorn_h11":
            continue
        if profile == "gunicorn_asgi":
            for dimension in ("line", "field", "count"):
                assert limits[dimension] == asgi[f"gunicorn_asgi.{dimension}"]["boundary"]
            continue
        if profile == "aiohttp":
            # The recorded cells are a GET line and a six-letter "X-Test" field line, so
            # aiohttp's target and value limits sit 13 and 8 bytes below them.
            assert limits["target"] == cells["aiohttp.line"]["boundary"] - (
                len("GET") + 2 + len("HTTP/1.1"))
            assert limits["field_value"] == cells["aiohttp.field"]["boundary"] - (
                len("X-Test") + 2)
            assert limits["count"] == cells["aiohttp.count"]["boundary"]
            continue
        for dimension in ("line", "field", "count"):
            cell = cells[f"{profile}.{dimension}"]
            expected = None if cell["capped"] else cell["boundary"]
            assert limits[dimension] == expected, (profile, dimension)


def test_model_accepts_the_boundary_and_rejects_one_more():
    cells = load("02_defaults")["cells"]
    for name, cell in cells.items():
        if cell["dimension"] == "total" or cell["capped"]:
            continue
        profile, dimension = cell["profile"], cell["dimension"]
        at = headroom.evaluate(profile, request_at(dimension, cell["boundary"]))
        over = headroom.evaluate(profile, request_at(dimension, cell["boundary"] + 1))
        assert at["ok"] is True, name
        assert over["ok"] is False, name
        assert over["code"] == cell["first_reject_status"], name


def test_aiohttp_follows_the_method_and_the_header_name():
    # POST adds one byte to the line and Authorization seven to the name. The old fixed
    # line and field boundaries (8,203 / 8,198) refused requests aiohttp accepts.
    big = "a" * 8190
    accepted = headroom.wire_sizes(
        "POST", "/" + "a" * 8189,
        [("Host", "t"), ("Authorization", big)])
    assert accepted["line"] == 8204 and accepted["field"] == 8205
    assert accepted["target"] == 8190 and accepted["field_value"] == 8190
    assert headroom.evaluate("aiohttp", accepted)["ok"] is True
    over_target = headroom.wire_sizes(
        "POST", "/" + "a" * 8190, [("Host", "t"), ("Authorization", big)])
    assert headroom.evaluate("aiohttp", over_target)["code"] == 400
    assert headroom.evaluate("aiohttp", over_target)["dimension"] == "target"
    over_value = headroom.wire_sizes(
        "GET", "/", [("Host", "t"), ("Authorization", "a" * 8191)])
    result = headroom.evaluate("aiohttp", over_value)
    assert result["code"] == 400 and result["dimension"] == "field_value"
    # A short name hides the value limit behind a line under the old 8,198 boundary.
    short = headroom.wire_sizes("GET", "/", [("Host", "t"), ("A", "a" * 8191)])
    assert short["field"] == 8194 and short["field_value"] == 8191
    assert headroom.evaluate("aiohttp", short)["code"] == 400


def test_gunicorn_field_limit_is_on_the_whole_line():
    line = headroom.wire_sizes("GET", "/", [("Host", "t"), ("Authorization", "a" * 8173)])
    assert line["field"] == 8188 and line["field_value"] == 8173
    assert headroom.evaluate("gunicorn", line)["ok"] is True
    over = headroom.wire_sizes("GET", "/", [("Host", "t"), ("Authorization", "a" * 8174)])
    assert headroom.evaluate("gunicorn", over)["code"] == 431


def test_gunicorn_asgi_profile_matches_the_measurement():
    data = load("12_gasgi")
    limits = headroom.LIMITS["gunicorn_asgi"]
    for dimension in ("line", "field", "count"):
        cell = data["cells"][f"gunicorn_asgi.{dimension}"]
        assert limits[dimension] == cell["boundary"]
        at = headroom.evaluate("gunicorn_asgi", request_at(dimension, cell["boundary"]))
        over = headroom.evaluate("gunicorn_asgi", request_at(dimension, cell["boundary"] + 1))
        assert at["ok"] is True
        assert over["ok"] is False and over["code"] == cell["first_reject_status"]
    assert data["refusals"]["gunicorn_asgi.line"]["status"] == 414
    assert data["refusals"]["gunicorn_asgi.field"]["status"] == 431
    assert data["refusals"]["gunicorn_asgi.count"]["status"] == 431


def test_h11_buffer_is_a_total_not_a_dimension():
    assert headroom.LIMITS["uvicorn_h11"]["buffer"] == 16384
    fits = headroom.evaluate("uvicorn_h11", {"line": 16, "field": 8, "count": 2,
                                             "total": 16384})
    beyond = headroom.evaluate("uvicorn_h11", {"line": 16, "field": 8, "count": 2,
                                               "total": 16385})
    assert fits["ok"] is True
    assert beyond["ok"] is None and beyond["code"] == 400
    assert "maybe 400" in headroom.describe(beyond)
    assert "maybe" not in headroom.describe(fits)


def test_gunicorn_field_zero_stays_at_the_default_limit():
    tuning = load("04_tuning")["cells"]
    assert headroom.LIMITS["gunicorn"]["field"] == 8188
    assert tuning["gunicorn_field_0"]["boundary"] == headroom.LIMITS["gunicorn"]["field"]
    at = headroom.evaluate("gunicorn", sizes_with("field", 8188))
    over = headroom.evaluate("gunicorn", sizes_with("field", 8189))
    assert at["ok"] is True
    assert over["ok"] is False and over["code"] == 431 and over["dimension"] == "field"


def test_uvicorn_worker_ignores_the_gunicorn_flags():
    tuning = load("04_tuning")["cells"]
    limits = headroom.LIMITS["gunicorn_uvicorn_worker"]
    assert limits["line"] == 65548 and limits["field"] is None and limits["count"] is None
    assert tuning["uvworker_line_100"]["boundary"] == limits["line"]
    assert tuning["uvworker_line_100"]["boundary"] != 100
    assert tuning["uvworker_field_100"]["capped"] is True
    assert tuning["uvworker_field_100"]["boundary"] > 100
    at = headroom.evaluate("gunicorn_uvicorn_worker", sizes_with("line", 65548))
    over = headroom.evaluate("gunicorn_uvicorn_worker", sizes_with("line", 65549))
    assert at["ok"] is True
    assert over["ok"] is False and over["code"] == 400 and over["dimension"] == "line"
    wide = headroom.evaluate("gunicorn_uvicorn_worker",
                              {"line": 100, "field": 300_000, "count": 1000,
                               "total": 300_000})
    assert wide["ok"] is True


def test_h11_incomplete_buffer_boundary_through_wire_sizes():
    headers = [("Host", "t")]
    base_total = headroom.wire_sizes("GET", "/", headers)["total"]

    def at_total(total):
        target = "/" + "a" * (total - base_total)
        sizes = headroom.wire_sizes("GET", target, headers)
        assert sizes["total"] == total
        return sizes

    fits = headroom.evaluate("uvicorn_h11", at_total(16384))
    over = headroom.evaluate("uvicorn_h11", at_total(16385))
    assert fits["ok"] is True and fits["code"] is None
    assert over["ok"] is None and over["code"] == 400 and over["limit"] == 16384
    assert over["value"] == 16385


def test_wire_sizes_with_no_headers():
    sizes = headroom.wire_sizes("GET", "/", [])
    assert sizes["line"] == 14 and sizes["field"] == 0 and sizes["count"] == 0
    assert sizes["field_value"] == 0 and sizes["target"] == 1
    assert sizes["total"] == 18


def test_capped_profiles_have_no_field_or_count_limit():
    for profile in ("uvicorn_httptools", "gunicorn_uvicorn_worker"):
        assert headroom.LIMITS[profile]["field"] is None
        assert headroom.LIMITS[profile]["count"] is None
        result = headroom.evaluate(profile, {"line": 100, "field": 500_000, "count": 10_000,
                                             "total": 500_000})
        assert result["ok"] is True


def test_tuning_flags_that_did_not_do_what_the_docs_say():
    tuning = load("04_tuning")["cells"]
    assert tuning["gunicorn_field_0"]["boundary"] == 8188
    assert tuning["gunicorn_field_0"]["boundary"] == load("02_defaults")["cells"][
        "gunicorn.field"]["boundary"]
    assert tuning["gunicorn_line_9000"]["boundary"] == 8190
    assert tuning["gunicorn_line_0"]["capped"] is True
    assert tuning["uvworker_line_100"]["boundary"] == 65548
    assert tuning["uvworker_field_100"]["capped"] is True


def test_asgi_worker_honours_the_flags_and_lets_zero_through():
    tuning = load("12_gasgi")["tuning"]
    assert tuning["asgi_line_100"]["boundary"] == 100
    assert tuning["asgi_line_8190"]["boundary"] == 8190
    assert tuning["asgi_field_16384"]["boundary"] == 16382
    assert tuning["asgi_fields_200"]["boundary"] == 200
    assert tuning["asgi_field_0"]["capped"] is True
    assert tuning["asgi_field_0"]["boundary"] > 8188
    assert tuning["asgi_fields_0"]["capped"] is True


def test_cli_reports_over_budget_with_exit_1():
    over = subprocess.run([sys.executable, str(MODULE), "--line", "42", "--field", "8200",
                           "--count", "30", "--total", "8400"],
                          capture_output=True, text=True, timeout=30)
    assert over.returncode == 1
    assert "gunicorn" in over.stdout and "431" in over.stdout
    assert "aiohttp" in over.stdout and "400" in over.stdout
    fits = subprocess.run([sys.executable, str(MODULE), "--line", "42", "--field", "4000",
                           "--count", "30", "--total", "4200"],
                          capture_output=True, text=True, timeout=30)
    assert fits.returncode == 0
    assert "431" not in fits.stdout


def test_cli_post_and_authorization_stay_accepted():
    done = subprocess.run([sys.executable, str(MODULE), "--profile", "aiohttp",
                           "--method", "POST", "--line", "8204", "--field", "8205",
                           "--field-name", "Authorization", "--count", "2",
                           "--total", "8300"],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stdout
    assert "ok" in done.stdout and "aiohttp" in done.stdout
