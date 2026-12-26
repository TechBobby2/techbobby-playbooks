"""The JSON records agree with each other and with the module."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def test_meta_counts():
    assert load("02_nginx.json")["meta"] == {
        "cells": 15, "runs_each": 5, "runs_total": 75, "configs": 6, "boundary": 1048576}
    assert load("03_aiohttp.json")["meta"] == {
        "cells": 11, "runs_each": 5, "runs_total": 55, "configs": 4,
        "default_client_max_size": 1048576}
    assert load("04_backends.json")["meta"] == {
        "cells": 15, "runs_each": 5, "runs_total": 75, "servers": 3,
        "boundary": 1048576, "five_mb": 5242880}
    post = load("16_post.json")
    assert post["meta"]["cells"] == 10 and post["meta"]["runs_each"] == 5
    assert post["meta"]["runs_total"] == 50
    assert post["meta"]["default_client_max_size"] == 1048576
    assert post["meta"]["text_overhead_bytes"] == 92 and post["meta"]["file_overhead_bytes"] == 151
    chunk = load("17_multipart_chunk.json")
    assert chunk["meta"]["cells"] == 3 and chunk["meta"]["runs_each"] == 5
    assert chunk["meta"]["runs_total"] == 15
    assert chunk["meta"]["default_client_max_size"] == 1048576
    assert chunk["meta"]["chunk_size"] == 65536
    curl_expect = load("18_curl_expect.json")
    assert curl_expect["meta"]["cells"] == 4 and curl_expect["meta"]["runs_each"] == 5
    assert curl_expect["meta"]["runs_total"] == 20
    cl_only = load("19_gunicorn_cl_only.json")
    assert cl_only["meta"]["cells"] == 2 and cl_only["meta"]["runs_each"] == 5
    assert cl_only["meta"]["runs_total"] == 10
    assert load("05_clients.json")["meta"] == {
        "cells": 8, "runs_each": 5,
        "variable_upload_cells": ["curl_no_expect_2m", "curl_no_expect_fail_2m"]}
    assert load("12_timing.json")["meta"] == {
        "cells": 8, "sessions": 5, "rounds_each": 9, "runs_total": 360}
    assert load("08_quickfix.json")["meta"] == {"commands": 5, "runs_each": 5}
    assert load("10_snippets.json")["meta"] == {"files": 2, "runs_each": 5, "diff_lines": [8]}


def test_nginx_cells_are_identical_and_on_boundary():
    cells = load("02_nginx.json")["cells"]
    assert len(cells) == 15
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    assert cells["cl_1m_default"]["status"] == 200
    assert cells["cl_1m_default"]["received"] == 1048576
    assert cells["cl_1m_default"]["backend_hits"] == 1
    assert cells["cl_1m_plus1_default"]["status"] == 413
    assert cells["cl_1m_plus1_default"]["reason"] == "Request Entity Too Large"
    assert cells["cl_1m_plus1_default"]["bytes"] == 183
    assert cells["cl_1m_plus1_default"]["backend_hits"] == 0
    assert cells["cl_2m_limit_2m"]["status"] == 200
    assert cells["cl_2m_plus1_limit_2m"]["status"] == 413
    assert cells["cl_4m_limit_0"]["status"] == 200
    assert cells["cl_1m_plus1_loc_25m"]["status"] == 200
    assert cells["cl_1m_plus1_loc_25m"]["received"] == 1048577
    assert cells["cl_1m_plus1_loc_25m"]["backend_hits"] == 1
    assert cells["buffering_off_1m_plus1"]["status"] == 413
    assert cells["error_page_json"]["bytes"] == 51
    assert cells["error_page_json"]["content_type"] == "application/json"
    assert cells["chunked_1m_default"]["status"] == 200
    assert cells["chunked_1m_plus1_default"]["status"] == 413
    assert cells["chunked_1m_plus1_default"]["bytes_sent_before_response"] == 1048577
    assert cells["chunked_2m_default"]["bytes_sent_before_response"] == 1114112
    assert cells["header_only_2m_default"]["status"] == 413
    assert cells["header_only_2m_default"]["body_sent"] == 0
    assert cells["header_only_2m_default"]["got_100"] is False
    assert cells["expect_2m_default"]["got_100"] is False
    assert cells["expect_5_default"]["got_100"] is True
    assert cells["expect_5_default"]["status"] == 200
    logs = load("02_nginx.json")["logs"]
    assert logs["too_large_body"] == "client intended to send too large body: 1048577 bytes"
    assert logs["too_large_chunked_2m"] == (
        "client intended to send too large chunked body: 1048576+65536 bytes")
    assert logs["temp_file"] == "a client request body is buffered to a temporary file"


def test_aiohttp_cells_are_identical_and_count_words():
    cells = load("03_aiohttp.json")["cells"]
    assert len(cells) == 11
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    assert cells["cl_1m_default"]["status"] == 200
    assert cells["cl_1m_plus1_default"]["status"] == 413
    assert cells["cl_1m_plus1_default"]["body"] == (
        "Maximum request body size 1048576 exceeded.")
    assert cells["cl_1m_plus1_default"]["reason"] == "Request Entity Too Large"
    assert cells["chunked_1m_default"]["status"] == 200
    assert cells["chunked_1m_plus1_default"]["status"] == 413
    assert cells["chunked_1m_plus1_default"]["bytes_sent_before_response"] == 1048577
    assert cells["header_only_2m_default"]["responded_within_500ms"] is False
    assert cells["expect_2m_default"]["got_100"] is True
    assert cells["expect_2m_default"]["status"] == 413
    assert cells["noread_cl_2m_default"]["status"] == 200
    assert cells["noread_cl_2m_default"]["noread"] is True
    assert cells["noread_chunked_2m_default"]["status"] == 200
    assert cells["cl_1024_limit_1024"]["status"] == 200
    assert cells["cl_1025_limit_1024"]["status"] == 413
    assert cells["cl_1025_limit_1024"]["body"] == "Maximum request body size 1024 exceeded."
    assert cells["cl_4m_limit_0"]["status"] == 200


def test_backend_cells():
    cells = load("04_backends.json")["cells"]
    assert len(cells) == 15
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    assert cells["gunicorn_cl_1m_plus1"]["status"] == 200
    assert cells["gunicorn_cl_1m_plus1"]["received"] == 1048577
    assert cells["gunicorn_cl_5m"]["received"] == 5242880
    assert cells["gunicorn_chunked_no_body"]["status"] is None
    assert cells["gunicorn_chunked_no_body"]["response_before_body"] is False
    assert cells["gunicorn_chunked_5m"]["status"] == 200
    assert cells["gunicorn_chunked_5m"]["received"] == 5242880
    assert cells["gunicorn_chunked_5m"]["bytes_sent_before_response"] == 5242880
    assert cells["uvicorn_cl_5m"]["received"] == 5242880
    assert cells["uvicorn_chunked_5m"]["received"] == 5242880
    assert cells["fastapi_raw_5m"]["received"] == 5242880
    assert cells["fastapi_multipart_text_1m"]["status"] == 200
    assert cells["fastapi_multipart_text_1m_plus1"]["status"] == 400
    assert cells["fastapi_multipart_text_1m_plus1"]["detail"] == (
        "Part exceeded maximum size of 1024KB.")
    assert cells["fastapi_urlencoded_1048571"]["status"] == 200
    assert cells["fastapi_urlencoded_1048572"]["status"] == 400
    assert cells["fastapi_urlencoded_1048572"]["detail"] == (
        "Field exceeded maximum size of 1024KB.")
    assert cells["fastapi_file_1m"]["rolled"] is False
    assert cells["fastapi_file_1m_plus1"]["rolled"] is True
    assert cells["fastapi_file_5m"]["rolled"] is True


def test_client_cells():
    cells = load("05_clients.json")["cells"]
    assert len(cells) == 8
    assert cells["curl_default_2m"]["http_code"] == 413
    assert cells["curl_default_2m"]["exitcode"] == 0
    assert cells["curl_default_2m"]["size_upload"] == 0
    assert cells["curl_fail_2m"]["exitcode"] == 22
    assert cells["curl_no_expect_2m"]["outcomes_identical"] is True
    assert cells["curl_no_expect_2m"]["size_upload_min"] == 65376
    assert cells["curl_no_expect_2m"]["size_upload_max"] == 261984
    assert cells["httpclient_2m"]["status"] == 413 and cells["httpclient_2m"]["exception"] == ""
    assert cells["httpclient_16m"]["status"] == 413
    assert cells["aiohttp_client_2m"]["status"] == 413


def test_sources_module_and_timing():
    sources = load("06_sources.json")
    assert sources["total"] == sources["verified"] == 37
    assert sources["docs_total"] == 10 and sources["source_total"] == 27
    assert sources["missing"] == []
    module = load("07_module.json")
    assert module["constants"]["nginx_default"] == 1048576
    assert module["constants"]["cloudflare_business"] == 209715200
    assert module["measured"]["aiohttp_body"]["kind"] == "aiohttp-body"
    assert module["measured"]["aiohttp_post_body"]["kind"] == "aiohttp-body"
    assert module["measured"]["aiohttp_body"]["limit_bytes"] == 1048576
    assert module["measured"]["starlette_part"]["kind"] == "starlette-part"
    assert module["measured"]["starlette_part"]["limit_bytes"] == 1048576
    assert module["measured"]["nginx_html"]["limit_bytes"] is None
    assert module["fallbacks"]["error_page_json_with_server"]["kind"] == "nginx-413"
    assert module["fallbacks"]["error_page_json_without_server"]["kind"] == "generic-413"
    assert module["fallbacks"]["error_page_json_after_pattern"]["kind"] == "custom-error-page"
    plans = module["plans"]
    assert plans["nginx25_aio1_free"]["lowest_limit"] == "aiohttp"
    sizes = module["sizes"]
    assert sizes["nginx25_aio1_free_30m"]["layer"] == "nginx"
    assert sizes["nginx25_aio1_free_150m"]["layer"] == "cloudflare"
    assert sizes["nginx25_aio1_free_2m"]["layer"] == "aiohttp"
    assert sizes["nginx25_aio1_free_1m"]["accepted"] is True
    timing = load("12_timing.json")["cells"]
    assert len(timing) == 8
    for name, cell in timing.items():
        assert 0 < cell["min_us"] <= cell["median_us"] <= cell["max_us"], name
        assert cell["session_low_us"] <= cell["session_high_us"], name
        assert cell["calls_per_s"] > 0, name


def test_preexisting_clean():
    pre = load("13_preexisting.json")
    assert pre["core_hits"] == [] and pre["slug_collision"] is False
    assert pre["title_collision"] is False
    assert pre["total_posts"] == 91 and pre["new_title_chars"] == 69


def test_worker_and_stream_records():
    workers = load("14_workers.json")
    assert workers["meta"]["workers"] == 5 and workers["meta"]["cells"] == 15
    assert workers["meta"]["runs_total"] == 75
    assert "wsgi.input.read()" in workers["meta"]["wsgi_read"]
    cells = workers["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    for key in ("sync", "gthread", "gevent", "tornado", "uvicorn"):
        assert cells[f"{key}_chunked_headers_only"]["status"] is None
        assert cells[f"{key}_chunked_headers_only"]["response_before_body"] is False
        assert cells[f"{key}_chunked_5m"]["status"] == 200
        assert cells[f"{key}_chunked_5m"]["received"] == 5242880
        assert cells[f"{key}_chunked_5m"]["bytes_sent_before_response"] == 5242880
        assert cells[f"{key}_cl_5m"]["received"] == 5242880
    stream = load("15_stream.json")
    assert stream["meta"]["cells"] == 10 and stream["meta"]["runs_total"] == 50
    scells = stream["cells"]
    for name, cell in scells.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    assert scells["read_cl_1m_plus1"]["status"] == 413
    assert scells["read_chunked_1m_plus1"]["status"] == 413
    assert scells["read_chunked_1m_plus1"]["bytes_sent_before_response"] == 1048577
    assert scells["iter_chunked_cl_1m"]["status"] == 200
    assert scells["iter_chunked_cl_1m_plus1"]["received"] == 1048577
    assert scells["iter_chunked_cl_2m"]["received"] == 2097152
    assert scells["iter_chunked_chunked_1m_plus1"]["received"] == 1048577
    assert scells["readany_cl_1m_plus1"]["received"] == 1048577
    assert scells["content_read_cl_1m_plus1"]["received"] == 1048577
    assert scells["iter_chunked_cl_1025_limit_1024"]["status"] == 200
    assert scells["iter_chunked_cl_1025_limit_1024"]["received"] == 1025
    post = load("16_post.json")["cells"]
    for name, cell in post.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    for key in ("post_url_1m", "post_mp_text_1m", "post_mp_file_1m"):
        assert post[key]["status"] == 200, key
    for key in ("post_url_1m_plus1", "post_mp_text_1m_plus1", "post_mp_file_1m_plus1"):
        assert post[key]["status"] == 413, key
        assert post[key]["body"] == "Maximum request body size 1048576 exceeded.", key
    assert post["post_url_1024_limit_1024"]["status"] == 200
    assert post["post_url_1025_limit_1024"]["status"] == 413
    assert post["part_text_1m"]["status"] == 200
    assert post["part_text_1m"]["received"] == 1048576
    assert post["part_text_1m_plus1"]["status"] == 413


def test_fastapi_form_cells():
    ff = load("20_fastapi_form.json")
    assert ff["meta"]["cells"] == 6 and ff["meta"]["runs_each"] == 5
    assert ff["meta"]["runs_total"] == 30
    assert ff["meta"]["default_max_part_size"] == 1048576
    assert ff["meta"]["raised_max_part_size"] == 2097152
    assert ff["meta"]["form_param_has_max_part_size"] is False
    cells = ff["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    assert cells["form_param_text_1m"]["status"] == 200
    assert cells["form_param_text_1m"]["field_bytes"] == 1048576
    assert cells["form_param_text_1m_plus1"]["status"] == 400
    assert cells["form_param_text_1m_plus1"]["detail"] == (
        "Part exceeded maximum size of 1024KB.")
    assert cells["request_form_default_1m_plus1"]["status"] == 400
    assert cells["request_form_2m_text_1m_plus1"]["status"] == 200
    assert cells["request_form_2m_text_1m_plus1"]["field_bytes"] == 1048577
    assert cells["request_form_2m_text_2m"]["status"] == 200
    assert cells["request_form_2m_text_2m"]["field_bytes"] == 2097152
    assert cells["request_form_2m_text_2m_plus1"]["status"] == 400
    assert cells["request_form_2m_text_2m_plus1"]["detail"] == (
        "Part exceeded maximum size of 2048KB.")


def test_part_read_chunk_loop_bypasses_and_curl_expect_cells():
    chunk = load("17_multipart_chunk.json")["cells"]
    assert set(chunk) == {"part_chunk_1m", "part_chunk_1m_plus1", "part_chunk_2m"}
    for name, cell in chunk.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
        assert cell["status"] == 200, name
    assert chunk["part_chunk_1m"]["received"] == 1048576
    assert chunk["part_chunk_1m_plus1"]["received"] == 1048577
    assert chunk["part_chunk_2m"]["received"] == 2097152
    curl_expect = load("18_curl_expect.json")["cells"]
    assert set(curl_expect) == {"expect_capture_1m", "expect_capture_1m_plus1", "curl_1m",
                               "curl_1m_plus1"}
    for name, cell in curl_expect.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    assert curl_expect["expect_capture_1m"]["expect_header"] is False
    assert curl_expect["expect_capture_1m"]["expect_runs"] == 0
    assert curl_expect["expect_capture_1m"]["content_length"] == 1048576
    assert curl_expect["expect_capture_1m_plus1"]["expect_header"] is True
    assert curl_expect["expect_capture_1m_plus1"]["expect_runs"] == 5
    assert curl_expect["expect_capture_1m_plus1"]["expect"] == "100-continue"
    assert curl_expect["curl_1m"]["http_code"] == 200
    assert curl_expect["curl_1m"]["size_upload"] == 1048576
    assert curl_expect["curl_1m_plus1"]["http_code"] == 413
    assert curl_expect["curl_1m_plus1"]["size_upload"] == 0
    cl_only = load("19_gunicorn_cl_only.json")["cells"]
    for name, cell in cl_only.items():
        assert cell["identical_runs"] == 5 and cell["runs"] == 5, name
    assert cl_only["cl_only_chunked_5m"]["status"] == 200
    assert cl_only["cl_only_chunked_5m"]["received"] == 0
    assert cl_only["cl_only_content_length_5m"]["status"] == 200
    assert cl_only["cl_only_content_length_5m"]["received"] == 5242880
