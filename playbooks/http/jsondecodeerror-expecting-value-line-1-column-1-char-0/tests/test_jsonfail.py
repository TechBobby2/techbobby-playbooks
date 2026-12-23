"""The jsonfail module against the behaviours the article measured."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

import jsonfail

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "sandbox" / "jsonfail.py"


def test_classify_names_the_body_by_first_bytes():
    assert jsonfail.classify(b"") == "empty"
    assert jsonfail.classify(b"  \n\t") == "white"
    assert jsonfail.classify(b"\xef\xbb\xbf{}") == "bom"
    assert jsonfail.classify('{"a": 1}'.encode("utf-16")) == "bom"
    assert jsonfail.classify('{"a": 1}'.encode("utf-16-le")) == "json"
    assert jsonfail.classify(b"\x1f\x8b\x08\x00{}") == "gzip"
    assert jsonfail.classify(b"<!DOCTYPE html>") == "html"
    assert jsonfail.classify(b"  <html>") == "html"
    assert jsonfail.classify(b'{"a": 1}') == "json"
    assert jsonfail.classify(b"[1, 2]") == "json"
    assert jsonfail.classify(b"plain text") == "text"
    assert jsonfail.classify(b"\x80\x81") == "binary"


def test_byte_offset_separates_characters_from_bytes():
    text = '{"city": "서울", "x": }'
    assert jsonfail.byte_offset(text, 20) == 24
    assert jsonfail.byte_offset("ascii", 5) == 5
    assert jsonfail.byte_offset('{"emoji": "😀", }', 15) == 18
    assert jsonfail.byte_offset('{"a": }', 6, "utf-16-le") == 12
    assert jsonfail.byte_offset('{"a": }', 6, "utf-8", 3) == 9


def test_byte_offset_follows_the_codec_and_the_bom():
    """json.loads(bytes) decodes first, so the offset must add the BOM and code-unit width."""
    broken_bom = b"\xef\xbb\xbf" + b'{"a": }'
    report = jsonfail.diagnose(broken_bom)
    assert (report["char"], report["byte_offset"]) == (6, 9)      # the UTF-8 formula says 6
    assert broken_bom[6:7] == b'"' and broken_bom[9:10] == b"}"
    broken_utf16 = '{"a": }'.encode("utf-16-le")
    report = jsonfail.diagnose(broken_utf16)
    assert (report["char"], report["byte_offset"]) == (6, 12)     # the UTF-8 formula says 6
    assert broken_utf16[12:14] == b"}\x00"
    assert jsonfail.diagnose('{"a": }'.encode("utf-16"))["byte_offset"] == 14
    korean = '{"city": "서울", "x": }'.encode("utf-16-le")
    assert jsonfail.diagnose(korean)["byte_offset"] == 40
    assert jsonfail.source_encoding(b"\xef\xbb\xbf{}") == ("utf-8", 3)
    assert jsonfail.source_encoding('{}'.encode("utf-16")) == ("utf-16-le", 2)
    assert jsonfail.source_encoding('{}'.encode("utf-16-le")) == ("utf-16-le", 0)


def test_byte_offset_survives_a_lone_surrogate_before_the_stop():
    """An unpaired surrogate before the stop must not replace the JSONDecodeError."""
    text = '{"a": "\ud800", "b": }'
    report = jsonfail.diagnose(text)
    assert report["ok"] is False
    assert report["error"] == "Expecting value"
    assert report["char"] == len(text) - 1
    assert report["byte_offset"] == len(text.encode("utf-8", "surrogatepass")) - 1
    assert jsonfail.byte_offset(text, len(text)) == len(text.encode("utf-8", "surrogatepass"))
    assert jsonfail.byte_offset('{"a": "\ud800"}', 8) == 10


def test_locate_matches_jsondecodeerror():
    text = '{"a":1}\r\n{"b":2}'
    assert jsonfail.locate(text, 9) == (2, 1)
    assert jsonfail.locate("abc", 0) == (1, 1)
    with pytest.raises(json.JSONDecodeError) as caught:
        json.loads(text)
    exc = caught.value
    assert jsonfail.locate(exc.doc, exc.pos) == (exc.lineno, exc.colno)


def test_excerpt_marks_the_position():
    out = jsonfail.excerpt('{"city": "서울", "x": }', 20, width=6)
    assert out == ' "x": <<HERE>>}'
    assert jsonfail.excerpt("abc", 0, width=2) == "<<HERE>>ab"


def test_diagnose_reports_the_html_502_body():
    html = (b"<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head>"
            b"<body><h1>502 Bad Gateway</h1></body></html>")
    report = jsonfail.diagnose(html, content_type="text/html", status=502)
    assert report["ok"] is False
    assert report["kind"] == "html"
    assert report["bytes"] == 108
    assert report["error"] == "Expecting value"
    assert (report["line"], report["column"], report["char"]) == (1, 1, 0)
    assert report["byte_offset"] == 0
    assert report["status"] == 502


def test_diagnose_keeps_the_character_and_byte_offset_apart():
    body = '{"city": "서울", "x": }'.encode("utf-8")
    report = jsonfail.diagnose(body)
    assert report["char"] == 20 and report["byte_offset"] == 24
    assert report["line"] == 1 and report["column"] == 21


def test_diagnose_accepts_bytes_that_the_bytes_path_accepts():
    bom = '{"ok": true}'.encode("utf-8-sig")
    assert jsonfail.diagnose(bom)["ok"] is True
    utf16 = '{"ok": true}'.encode("utf-16")
    assert jsonfail.diagnose(utf16)["ok"] is True
    refused = jsonfail.diagnose('{"ok": true}')
    assert refused["ok"] is True


def test_diagnose_refuses_a_bom_string():
    report = jsonfail.diagnose('\ufeff{"ok": true}')
    assert report["ok"] is False
    assert report["error"].startswith("Unexpected UTF-8 BOM")


def test_diagnose_names_a_latin1_body_as_binary_decode_failure():
    report = jsonfail.diagnose('{"city": "café"}'.encode("latin-1"))
    assert report["ok"] is False
    assert report["kind"] == "binary"
    assert "utf-8" in report["error"]


def test_describe_is_one_line():
    line = jsonfail.describe(b"<!DOCTYPE html>", content_type="text/html", status=502)
    assert "\n" not in line
    assert line.startswith("502 text/html | 15 bytes | html | Expecting value at line 1")
    valid = jsonfail.describe(b'{"ok": true}', content_type="application/json", status=200)
    assert valid.endswith("valid JSON: {'ok': True}")


def test_describe_with_the_caught_error_never_calls_a_failing_body_valid_json():
    bom = '{"ok": true}'.encode("utf-8-sig")
    plain = jsonfail.describe(bom, content_type="application/json", status=200)
    assert plain.endswith("valid JSON: {'ok': True}")
    caught = ValueError("Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)")
    line = jsonfail.describe(bom, content_type="application/json", status=200, error=caught)
    assert "valid JSON" not in line
    assert "client raised ValueError: Unexpected UTF-8 BOM" in line
    assert "bytes parse: {'ok': True}" in line
    failed = jsonfail.describe(b"<!DOCTYPE html>", content_type="text/html", status=502,
                               error=ValueError("Expecting value"))
    assert failed.endswith("| client raised ValueError: Expecting value")


def test_cli_exit_codes_and_output():
    done = subprocess.run([sys.executable, str(MODULE), "--status", "502",
                           "--content-type", "text/html"], input=b"<!DOCTYPE html>",
                          capture_output=True, timeout=30)
    assert done.returncode == 1
    assert b"Expecting value" in done.stdout
    done = subprocess.run([sys.executable, str(MODULE), "--status", "200",
                           "--content-type", "application/json"], input=b'{"ok": true}',
                          capture_output=True, timeout=30)
    assert done.returncode == 0
    assert b"valid JSON" in done.stdout
