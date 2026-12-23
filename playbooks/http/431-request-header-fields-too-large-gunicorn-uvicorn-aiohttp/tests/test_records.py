"""The recorded matrices: every cell, its outcome and its repeat count."""
from __future__ import annotations

import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_default_matrix_shape_and_repeat():
    data = load("02_defaults")
    meta = data["meta"]
    assert meta == {"profiles": 5, "dimensions": 4, "cells": 20, "runs_each": 7,
                    "runs_total": 140}
    for name, cell in data["cells"].items():
        assert cell["identical_runs"] == 7, name
        assert len(cell["runs"]) == 7
    cells = data["cells"]
    assert cells["gunicorn.line"]["boundary"] == 4094
    assert cells["gunicorn.field"]["boundary"] == 8188
    assert cells["gunicorn.count"]["boundary"] == 100
    assert cells["gunicorn.total"]["boundary"] == 98918
    assert cells["gunicorn.line"]["first_reject_status"] == 414
    assert cells["gunicorn.field"]["first_reject_status"] == 431
    assert cells["gunicorn.count"]["first_reject_status"] == 431
    assert cells["aiohttp.line"]["boundary"] == 8203
    assert cells["aiohttp.field"]["boundary"] == 8198
    assert cells["aiohttp.count"]["boundary"] == 128
    assert cells["aiohttp.total"]["boundary"] == 126917
    assert {cells[f"aiohttp.{d}"]["first_reject_status"] for d in
            ("line", "field", "count", "total")} == {400}
    assert cells["http_server.line"]["boundary"] == 65534
    assert cells["http_server.field"]["boundary"] == 65534
    assert cells["http_server.count"]["boundary"] == 99
    assert cells["http_server.total"]["boundary"] == 97919
    assert cells["http_server.line"]["first_reject_status"] == 414
    assert cells["http_server.count"]["first_reject_status"] == 431
    assert cells["uvicorn_httptools.line"]["boundary"] == 65548
    assert cells["uvicorn_httptools.line"]["first_reject_status"] == 400
    assert cells["gunicorn_uvicorn_worker.line"]["boundary"] == 65548
    for profile in ("uvicorn_httptools", "gunicorn_uvicorn_worker"):
        for dim in ("field", "count", "total"):
            assert cells[f"{profile}.{dim}"]["capped"] is True


def test_h11_drip_and_single_write():
    data = load("03_h11")
    cells = data["cells"]
    assert data["meta"]["runs_each"] == 7
    assert cells["drip.4096.line"]["boundary"] == 20480
    assert cells["drip.4096.field"]["boundary"] == 20480
    assert cells["drip.4096.total"]["boundary"] == 19997
    assert cells["drip.8192.total"]["boundary"] == 23993
    assert cells["drip.16384.total"]["boundary"] == 31985
    for name in ("drip.4096.line", "drip.4096.field", "drip.4096.total", "drip.8192.total",
                 "drip.16384.total", "flag65536.drip.4096.total", "flag65536.drip.8192.total"):
        assert cells[name]["identical_runs"] == 7, name
    assert cells["single.32984"]["accepted_runs"] == 7
    assert cells["single.98918"]["accepted_runs"] == 4
    assert cells["single.131917"]["accepted_runs"] == 0
    assert cells["single.163917"]["accepted_runs"] == 0
    assert cells["flag65536.drip.4096.total"]["boundary"] == 68948
    assert cells["flag65536.drip.8192.total"]["boundary"] == 72944


def test_tuning_cells_and_surprises():
    data = load("04_tuning")
    assert data["meta"]["cells"] == 12 and data["meta"]["runs_each"] == 7
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    assert cells["gunicorn_line_8190"]["boundary"] == 8190
    assert cells["gunicorn_line_9000"]["boundary"] == 8190
    assert cells["gunicorn_line_0"]["capped"] is True
    assert cells["gunicorn_field_16384"]["boundary"] == 16382
    assert cells["gunicorn_field_0"]["boundary"] == 8188
    assert cells["gunicorn_fields_200"]["boundary"] == 200
    assert cells["gunicorn_fields_300"]["boundary"] == 300
    assert cells["uvworker_line_100"]["boundary"] == 65548
    assert cells["uvworker_field_100"]["capped"] is True
    assert cells["aiohttp_line_16384"]["boundary"] == 16397
    assert cells["aiohttp_field_16384"]["boundary"] == 16392
    assert cells["aiohttp_headers_256"]["boundary"] == 256


def test_status_cells():
    data = load("05_status")
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    assert cells["gunicorn.line"]["status"] == 414
    assert cells["gunicorn.line"]["reason"] == "URI Too Long"
    assert cells["gunicorn.field"]["status"] == 431
    assert cells["gunicorn.field"]["reason"] == "Request Header Fields Too Large"
    assert cells["gunicorn.field"]["connection_header"] == "close"
    assert cells["gunicorn.field"]["closed_after"] is True
    assert {cells[f"aiohttp.{d}"]["status"] for d in ("line", "field", "count")} == {400}
    assert "Got more than 8190 bytes when reading" in cells["aiohttp.field"]["body_head"]
    assert cells["aiohttp.count"]["body_head"] == "Too many headers received"
    assert cells["http_server.line"]["reason"] == "Request-URI Too Long"
    assert cells["http_server.field"]["reason"] == "Line too long"
    assert cells["http_server.count"]["reason"] == "Too many headers"
    for dim in ("line", "field", "count"):
        assert cells[f"uvicorn_h11.{dim}"]["body_head"] == "Invalid HTTP request received."
        assert cells[f"uvicorn_h11.{dim}"]["status"] == 400
    assert cells["uvicorn_httptools.line"]["status"] == 400
    assert cells["gunicorn_uvicorn_worker.line"]["status"] == 400
    assert data["clients"]["curl"]["curl_rc"] == 0
    assert data["clients"]["curl"]["curl_http_code"] == "431"
    assert data["clients"]["httpx_status"] == 431


def test_cut_points():
    cells = load("06_cut")["cells"]
    assert len(cells) == 6
    assert cells["gunicorn"]["answer_point"] == 200036
    assert cells["gunicorn"]["early"] is False
    assert cells["aiohttp"]["status"] == 400
    assert set(cells["aiohttp"]["answered_values"]) <= {9216, 10240}
    assert cells["http_server"]["answer_point"] == 66560
    assert cells["uvicorn_h11"]["answer_point"] == 17408
    assert cells["uvicorn_httptools"]["status"] == 200
    assert cells["uvicorn_httptools"]["early"] is False
    assert cells["gunicorn_uvicorn_worker"]["status"] == 200
    for name in ("gunicorn", "http_server", "uvicorn_h11", "uvicorn_httptools",
                 "gunicorn_uvicorn_worker"):
        assert cells[name]["identical_runs"] == 7, name


def test_cut_control_cells():
    data = load("06_cut_control")
    assert data["meta"]["runs_each"] == 7
    assert [condition["name"] for condition in data["meta"]["conditions"]] == ["4k_1ms", "1k_0ms"]
    cells = data["cells"]
    assert cells["4k_1ms"]["gunicorn"]["point"] == 200036
    assert cells["4k_1ms"]["aiohttp"]["point"] == 12288
    assert cells["4k_1ms"]["http_server"]["point"] == 69632
    assert cells["4k_1ms"]["uvicorn_h11"]["point"] == 20480
    for name in ("gunicorn", "uvicorn_httptools", "gunicorn_uvicorn_worker"):
        assert cells["4k_1ms"][name]["point"] == 200036
    assert cells["4k_1ms"]["uvicorn_httptools"]["status"] == 200
    assert cells["1k_0ms"]["uvicorn_h11"]["early"] is True
    assert cells["1k_0ms"]["aiohttp"]["min"] <= cells["1k_0ms"]["aiohttp"]["point"] \
        <= cells["1k_0ms"]["aiohttp"]["max"]
    for condition in cells.values():
        for name, cell in condition.items():
            assert len(cell["runs"]) == 7, name
            assert cell["min"] <= cell["point"] <= cell["max"], name


def test_h11_single_write_race_followup():
    data = load("03b_h11_race")
    single = data["single"]
    assert single["bytes"] == 98918 and single["runs_total"] == 40
    assert len(single["runs"]) == 40
    assert single["accepted_runs"] == single["runs"].count(200)
    assert single["rejected_runs"] == single["runs"].count(400)
    assert single["accepted_runs"] + single["rejected_runs"] == 40
    assert data["endpoints"]["65951"]["accepted_runs"] == 18
    assert data["endpoints"]["131917"]["accepted_runs"] == 0
    split = data["split"]
    assert split["16384"]["accepted_runs"] == 7 and split["16384"]["rejected_runs"] == 0
    assert split["16385"]["rejected_runs"] == 7 and split["16385"]["accepted_runs"] == 0
    assert split["20480"]["rejected_runs"] == 7


def test_worker_warning_record():
    data = load("11_worker_warning")
    assert data["log_error"]["warning_observed"] is False
    assert data["log_info"]["warning_observed"] is False
    assert data["log_info_warnings_default"]["warning_observed"] is True
    line = data["log_info_warnings_default"]["warning_lines"][0]
    assert "uvicorn.workers" in line and "deprecated" in line


def test_gunicorn_asgi_worker_record():
    data = load("12_gasgi")
    assert data["meta"]["runs_each"] == 7
    assert data["meta"]["cells"] == 4 and data["meta"]["tuning_cells"] == 7
    assert data["meta"]["refusal_cells"] == 3
    cells = data["cells"]
    assert cells["gunicorn_asgi.line"]["boundary"] == 4094
    assert cells["gunicorn_asgi.field"]["boundary"] == 8188
    assert cells["gunicorn_asgi.count"]["boundary"] == 100
    assert cells["gunicorn_asgi.total"]["boundary"] == 98918
    assert cells["gunicorn_asgi.line"]["first_reject_status"] == 414
    assert cells["gunicorn_asgi.field"]["first_reject_status"] == 431
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    tuning = data["tuning"]
    assert tuning["asgi_line_100"]["boundary"] == 100
    assert tuning["asgi_line_8190"]["boundary"] == 8190
    assert tuning["asgi_field_16384"]["boundary"] == 16382
    assert tuning["asgi_fields_200"]["boundary"] == 200
    assert tuning["asgi_field_0"]["capped"] is True
    assert tuning["asgi_fields_0"]["capped"] is True
    # The 1.2 MB line search of --limit-request-line 0 moved once (one run stopped at
    # 1,120,323); every other flag cell agreed in all seven runs.
    assert tuning["asgi_line_0"]["identical_runs"] >= 6
    assert all(cell["identical_runs"] == 7 for name, cell in tuning.items()
               if name != "asgi_line_0")
    refusals = data["refusals"]
    assert refusals["gunicorn_asgi.line"]["status"] == 414
    assert refusals["gunicorn_asgi.line"]["reason"] == "URI Too Long"
    assert refusals["gunicorn_asgi.line"]["body_head"] == "Request line is too large"
    assert refusals["gunicorn_asgi.field"]["status"] == 431
    assert refusals["gunicorn_asgi.field"]["body_head"] == "Request header field is too large"
    assert refusals["gunicorn_asgi.count"]["status"] == 431
    assert refusals["gunicorn_asgi.count"]["body_head"] == "Too many headers"
    for dim in ("line", "field", "count"):
        assert refusals[f"gunicorn_asgi.{dim}"]["connection_header"] == "close"
        assert refusals[f"gunicorn_asgi.{dim}"]["closed_after"] is True
        assert refusals[f"gunicorn_asgi.{dim}"]["identical_runs"] == 7


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["versions"]["gunicorn"] == "27.0.1"
    assert host["versions"]["uvicorn"] == "0.54.0"
    assert host["versions"]["aiohttp"] == "3.14.5"
    assert host["versions"]["h11"] == "0.16.0"
    assert host["versions"]["httptools"] == "0.9.0"
