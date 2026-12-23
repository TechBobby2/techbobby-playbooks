"""The recorded matrices: every cell, its outcome and its repeat count."""
from __future__ import annotations

import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["versions"]["httpx"] == "0.28.1"
    assert host["versions"]["requests"] == "2.34.2"
    assert host["versions"]["fastapi"] == "0.162.7"
    assert host["versions"]["starlette"] == "1.10.0"
    assert host["versions"]["flask"] == "3.1.3"


def test_body_cells():
    data = load("02_bodies")
    assert data["meta"] == {"cells": 25, "runs_each": 7, "runs_total": 175}
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    failures = [cell for cell in cells.values() if not cell["ok"]]
    assert len(failures) == 20
    assert sum(1 for cell in failures if cell["msg"] == "Expecting value") == 10
    assert sum(1 for cell in failures if cell["pos"] == 0) == 7
    assert cells["empty"]["msg"] == "Expecting value"
    assert (cells["empty"]["lineno"], cells["empty"]["colno"], cells["empty"]["pos"]) == (1, 1, 0)
    assert cells["html_page"]["pos"] == 0
    assert cells["html_leading_newline"]["lineno"] == 2
    assert cells["html_leading_newline"]["pos"] == 1
    assert cells["spaces"]["colno"] == 4 and cells["spaces"]["pos"] == 3
    assert cells["newline_spaces"]["lineno"] == 2 and cells["newline_spaces"]["pos"] == 4
    assert cells["single_quotes"]["msg"] == "Expecting property name enclosed in double quotes"
    assert cells["single_quotes"]["pos"] == 1
    assert cells["trailing_comma"]["pos"] == 8
    assert cells["truncated_object"]["msg"] == "Expecting ',' delimiter"
    assert cells["truncated_object"]["pos"] == 7
    assert cells["unterminated_string"]["msg"] == "Unterminated string starting at"
    assert cells["unterminated_string"]["pos"] == 6
    assert cells["two_objects"]["msg"] == "Extra data"
    assert (cells["two_objects"]["lineno"], cells["two_objects"]["colno"],
            cells["two_objects"]["pos"]) == (2, 1, 8)
    assert cells["crlf_two_objects"]["pos"] == 9
    assert cells["bom_string"]["msg"].startswith("Unexpected UTF-8 BOM")
    assert cells["bom_string"]["pos"] == 0
    assert cells["korean_error"]["pos"] == 20 and cells["korean_error"]["colno"] == 21
    assert cells["emoji_error"]["pos"] == 15
    assert cells["null_scalar"]["ok"] and cells["null_scalar"]["value_repr"] == "None"
    assert cells["nan_literal"]["ok"] and cells["nan_literal"]["value_repr"] == "nan"
    assert cells["infinity_literal"]["ok"]
    assert cells["garbage_after"]["msg"] == "Extra data" and cells["garbage_after"]["pos"] == 8
    assert cells["comma_list"]["pos"] == 1
    assert cells["sse_line"]["pos"] == 0
    assert cells["gzip_text"]["msg"] == "Expecting value"


def test_encoding_cells():
    data = load("03_encodings")
    assert data["meta"]["cells"] == 14 and data["meta"]["runs_each"] == 7
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    assert sum(1 for cell in cells.values() if cell["ok"]) == 7
    assert sum(1 for cell in cells.values()
               if cell["error_type"] == "UnicodeDecodeError") == 4
    assert cells["utf8_bom"]["detected"] == "utf-8-sig" and cells["utf8_bom"]["ok"]
    assert cells["utf16_bom"]["detected"] == "utf-16" and cells["utf16_bom"]["ok"]
    assert cells["utf16_le_nobom"]["detected"] == "utf-16-le" and cells["utf16_le_nobom"]["ok"]
    assert cells["utf32_le_nobom"]["detected"] == "utf-32-le" and cells["utf32_le_nobom"]["ok"]
    assert cells["latin1_eacute"]["error_type"] == "UnicodeDecodeError"
    assert cells["latin1_eacute"]["pos"] == 13
    assert cells["cp949_korean"]["pos"] == 10
    assert cells["gzip_magic"]["pos"] == 1
    assert cells["utf8_bom_only"]["msg"] == "Expecting value"
    assert cells["utf8_bom_only"]["pos"] == 0
    assert cells["ascii_plus_nul"]["msg"] == "Extra data"
    assert cells["ascii_plus_nul"]["pos"] == 12


def test_client_cells():
    data = load("04_clients")
    assert data["meta"]["cells"] == 36 and data["meta"]["runs_each"] == 7
    assert data["meta"]["responses"] == 12 and data["meta"]["clients"] == ["httpx", "requests", "urllib"]
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    assert cells["httpx.html_502"]["error_type"] == "JSONDecodeError"
    assert cells["requests.html_502"]["error_type"] == "JSONDecodeError"
    assert cells["urllib.html_502"]["error_type"] == "HTTPError"
    assert cells["httpx.bom_json"]["ok"] and cells["urllib.bom_json"]["ok"]
    assert cells["requests.bom_json"]["msg"].startswith("Unexpected UTF-8 BOM")
    assert cells["httpx.latin1_json"]["error_type"] == "UnicodeDecodeError"
    assert cells["urllib.latin1_json"]["error_type"] == "UnicodeDecodeError"
    assert cells["requests.latin1_json"]["ok"]
    assert cells["httpx.utf16_json"]["ok"] and cells["urllib.utf16_json"]["ok"]
    assert cells["requests.utf16_json"]["msg"] == "Expecting value"
    assert cells["requests.utf16_json"]["pos"] == 0
    for client in ("httpx", "requests", "urllib"):
        assert cells[f"{client}.text_plain_json"]["ok"]
        assert cells[f"{client}.empty_200"]["msg"] == "Expecting value"
        assert cells[f"{client}.empty_204"]["msg"] == "Expecting value"
        assert cells[f"{client}.truncated_json"]["pos"] == 7
        assert cells[f"{client}.trailing_html"]["msg"] == "Extra data"
        assert cells[f"{client}.trailing_html"]["pos"] == 12
    assert cells["requests.latin1_json"]["ok"]


def test_server_cells():
    data = load("05_servers")
    assert data["meta"]["cells"] == 21 and data["meta"]["runs_each"] == 7
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    assert cells["fastapi_items.valid"]["status"] == 200
    invalid = cells["fastapi_items.invalid_json"]
    assert invalid["status"] == 422
    assert invalid["detail_type"] == "json_invalid"
    assert invalid["detail_loc"] == "body.9"
    assert invalid["detail_error"] == "Expecting value"
    assert cells["fastapi_items.empty"]["detail_type"] == "missing"
    assert cells["fastapi_items.text_plain"]["detail_type"] == "model_attributes_type"
    assert cells["fastapi_items.null"]["detail_type"] == "model_attributes_type"
    assert cells["fastapi_items.array"]["detail_type"] == "model_attributes_type"
    assert cells["fastapi_items.wrong_type"]["detail_type"] == "string_type"
    assert cells["fastapi_items.wrong_type"]["detail_loc"] == "body.name"
    assert cells["fastapi_raw.invalid_json"]["status"] == 500
    assert cells["fastapi_raw.invalid_json"]["content_type"].startswith("text/plain")
    assert cells["fastapi_raw.invalid_json"]["body_head"] == "Internal Server Error"
    assert cells["fastapi_raw.empty"]["status"] == 500
    assert cells["fastapi_raw.valid"]["status"] == 200
    assert cells["fastapi_raw.null"]["status"] == 500
    assert cells["fastapi_raw.array"]["status"] == 200
    assert cells["flask_items.valid"]["status"] == 200
    assert cells["flask_items.invalid_json"]["status"] == 400
    assert cells["flask_items.invalid_json"]["content_type"].startswith("text/html")
    assert cells["flask_items.empty"]["status"] == 400
    assert cells["flask_items.text_plain"]["status"] == 415
    assert cells["flask_items.null"]["status"] == 200


def test_stream_cells():
    data = load("06_streams")
    assert data["meta"]["cells"] == 9 and data["meta"]["runs_each"] == 7
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    assert cells["ndjson_line1"]["ok"] and cells["ndjson_line2"]["ok"]
    assert cells["ndjson_line4"]["ok"]
    broken = cells["ndjson_line3_broken"]
    assert (broken["msg"], broken["lineno"], broken["colno"], broken["pos"]) == \
        ("Expecting value", 1, 8, 7)
    whole = cells["ndjson_whole"]
    assert (whole["msg"], whole["lineno"], whole["colno"], whole["pos"]) == \
        ("Extra data", 2, 1, 10)
    assert cells["sse_data_line"]["msg"] == "Expecting value"
    assert cells["sse_blank_line"]["pos"] == 0
    pair = cells["truncated_pair"]
    assert (pair["msg"], pair["lineno"], pair["colno"], pair["pos"]) == \
        ("Extra data", 1, 10, 9)
    steps = cells["raw_decode"]["steps"]
    assert [(step["step"], step["ok"], step["start"], step["end"], step["pos"])
            for step in steps] == [(1, True, 0, 8, None), (2, True, 8, 16, None),
                                   (3, False, 16, None, 22)]
    assert steps[2]["colno"] == 23


def test_position_cells():
    data = load("07_positions")
    assert data["meta"]["cells"] == 7 and data["meta"]["runs_each"] == 7
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    for cell in cells.values():
        assert cell["doc_len"] == cell["chars"]
        assert cell["doc_is_the_string"]
    assert (cells["korean_error"]["pos"], cells["korean_error"]["byte_offset"],
            cells["korean_error"]["delta"]) == (20, 24, 4)
    assert (cells["emoji_error"]["pos"], cells["emoji_error"]["byte_offset"],
            cells["emoji_error"]["delta"]) == (15, 18, 3)
    assert cells["crlf_two_objects"]["pos"] == 9 and cells["crlf_two_objects"]["lineno"] == 2
    assert cells["korean_then_html"]["lineno"] == 2 and cells["korean_then_html"]["colno"] == 1
    assert cells["bom_then_json"]["msg"].startswith("Unexpected UTF-8 BOM")
    assert cells["ascii_trailing"]["delta"] == 0


def test_timing_cells():
    data = load("08_timing")
    meta = data["meta"]
    assert meta["cells"] == 9
    assert (meta["sessions"], meta["rounds_each"], meta["samples_each"]) == (3, 15, 45)
    assert meta["rounds_total"] == 405
    assert meta["timer_step_ns"] > 0
    assert meta["sessions"] * meta["rounds_each"] == meta["samples_each"]
    cells = data["cells"]
    for cell in cells.values():
        assert cell["samples"] == 45
        assert len(cell["rounds_ms"]) == 45
        assert len(cell["sessions"]) == 3
        assert cell["min_ms"] <= cell["median_ms"] <= cell["p95_ms"] <= cell["max_ms"], cell["size"]
        assert cell["session_low_ms"] <= cell["session_mid_ms"] <= cell["session_high_ms"]
        assert cell["session_spread_ms"] == round(
            cell["session_high_ms"] - cell["session_low_ms"], 4)
        assert cell["batch_calls"] >= 1
    assert cells["large.valid"]["chars"] == 1129781
    assert cells["large.error_at_end"]["chars"] == 1129782
    assert cells["large.error_at_start"]["median_ms"] < 0.01
    assert cells["large.error_at_end"]["median_ms"] > cells["large.error_at_start"]["median_ms"]
    assert cells["medium.valid"]["chars"] == 269781
    # The char-0 rows are timed as a batch, so a per-call mean is far above one clock read.
    assert cells["large.error_at_start"]["batch_calls"] > 1
    assert cells["large.error_at_end"]["batch_calls"] == 1


def test_loopback_record():
    data = load("12_loopback")
    assert data["meta"]["cells"] == 2 and data["meta"]["runs_each"] == 7
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    items = cells["fastapi_items.invalid_json"]
    assert (items["status"], items["detail_type"], items["detail_loc"]) == (422, "json_invalid", "body.9")
    raw = cells["fastapi_raw.invalid_json"]
    assert raw["status"] == 500
    assert raw["content_type"].startswith("text/plain")
    assert raw["body_head"] == "Internal Server Error"
    assert all(data["matches_inprocess"].values())


def test_byte_offset_record():
    data = load("13_byte_offset")
    assert data["meta"] == {"cells": 5, "runs_each": 7, "runs_total": 35}
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    bom = cells["bom_broken"]
    assert (bom["pos"], bom["wrong_byte_offset"], bom["byte_offset"]) == (6, 6, 9)
    assert (bom["detected"], bom["bom_bytes"], bom["byte_at_offset"]) == ("utf-8-sig", 3, "b'}'")
    assert bom["byte_at_wrong"] == 'b\'":\''
    assert (cells["utf16_le_broken"]["pos"], cells["utf16_le_broken"]["wrong_byte_offset"],
            cells["utf16_le_broken"]["byte_offset"]) == (6, 6, 12)
    assert cells["utf16_le_broken"]["detected"] == "utf-16-le"
    assert (cells["utf16_bom_broken"]["detected"], cells["utf16_bom_broken"]["bom_bytes"],
            cells["utf16_bom_broken"]["byte_offset"]) == ("utf-16", 2, 14)
    assert (cells["utf16_le_korean"]["pos"], cells["utf16_le_korean"]["wrong_byte_offset"],
            cells["utf16_le_korean"]["byte_offset"]) == (20, 24, 40)
    assert cells["utf16_le_emoji"]["byte_offset"] == 32
    for cell in cells.values():
        assert cell["byte_at_offset"].startswith("b'}")


def test_flask_debug_record():
    data = load("14_flask_debug")
    assert data["meta"]["cells"] == 4 and data["meta"]["runs_each"] == 7
    assert data["status_same"] is True
    cells = data["cells"]
    assert all(cell["identical_runs"] == 7 for cell in cells.values())
    assert cells["debug_off.invalid_json"]["status"] == 400
    assert cells["debug_on.invalid_json"]["status"] == 400
    assert cells["debug_on.invalid_json"]["content_type"].startswith("text/html")
    assert cells["debug_off.invalid_json"]["named_the_parser"] is False
    assert cells["debug_on.invalid_json"]["named_the_parser"] is True
    assert cells["debug_on.invalid_json"]["description"] == (
        "Failed to decode JSON object: Expecting value: line 1 column 10 (char 9)")
    assert cells["debug_on.empty"]["description"] == (
        "Failed to decode JSON object: Expecting value: line 1 column 1 (char 0)")
    assert "could not understand" in cells["debug_off.invalid_json"]["description"]


def test_preexisting_record():
    data = load("10_preexisting")
    assert data["total_posts"] == 87
    assert data["core_hits"] == []
    assert data["slug_collision"] is False
    assert data["title_collision"] is False
    assert data["new_title_chars"] == 69


def test_quickfix_log_record():
    data = load("15_quickfix_log")
    assert data["runs"] == 7 and data["identical_runs"] == 7
    assert (data["status"], data["content_type"], data["bytes"]) == (200, "application/json", 15)
    assert data["client_raised"] == "JSONDecodeError"
    assert data["line"] == (
        "response.json() failed: 200 application/json | 15 bytes | bom | client raised "
        "JSONDecodeError: Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 "
        "(char 0) | bytes parse: {'ok': True}")
    assert data["valid_json_claim"] is False
    assert data["has_client_raised"] and data["has_bytes_parse"]


def test_example_record():
    data = load("11_example")
    assert data["exit"] == 1 and data["korean_exit"] == 1 and data["fits_exit"] == 0
    assert "108 bytes | html" in data["combined"]
    assert "char 20, byte 24" in data["combined_korean"]
    assert "valid JSON" in data["combined_fits"]
