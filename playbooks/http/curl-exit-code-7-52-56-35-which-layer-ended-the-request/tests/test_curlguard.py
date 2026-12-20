"""curlguard: the table, the stderr parser and the retry decision."""
from __future__ import annotations

import os
import pathlib
import shlex
import subprocess

import pytest

import curlguard
from curlguard import (Attempt, CODES, classify, curl_retry_flag, parse_attempts,
                       retry_plan)

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_every_measured_code_has_an_entry_and_nothing_else_does():
    assert sorted(CODES) == [0, 6, 7, 18, 22, 28, 35, 52, 56, 58, 60]
    for code, entry in CODES.items():
        assert entry.code == code
        assert entry.name and entry.layer and entry.next_step


def test_the_measured_retry_flags_are_the_ones_the_retry_cells_found():
    assert classify(7).retried_by == "--retry-connrefused"
    assert classify(28).retried_by == "--retry"
    for code in (18, 22, 35, 52, 56, 58, 60):
        assert classify(code).retried_by == "--retry-all-errors", code
    for code in (0, 6):
        assert classify(code).retried_by is None, code


def test_layers_follow_the_ending_that_produced_the_code():
    assert classify(7).layer == "connect"
    assert classify(35).layer == "tls"
    assert classify(52).layer == "http"
    assert classify(56).layer == "recv"
    assert classify(60).layer == "tls-verify"
    assert classify(58).layer == "local"


def test_an_unknown_code_is_named_rather_than_guessed():
    entry = classify(99)
    assert entry.code == 99
    assert entry.layer == "unknown"
    assert entry.retried_by is None
    assert "stderr" in entry.next_step


def test_parse_attempts_reads_one_line_per_failed_attempt():
    stderr = ("curl: (52) Empty reply from server\n"
              "curl: (52) Empty reply from server\n"
              "curl: (52) Empty reply from server\n")
    attempts = parse_attempts(stderr)
    assert attempts == [Attempt(52, "Empty reply from server")] * 3


def test_parse_attempts_keeps_the_code_of_a_retried_7_and_ignores_other_lines():
    stderr = ("curl: (7) Failed to connect to 127.0.0.1 port 3999 after 0 ms: "
              "Could not connect to server\n"
              "curl: (7) Failed to connect to 127.0.0.1 port 3999 after 0 ms: "
              "Could not connect to server\n"
              "\n")
    attempts = parse_attempts(stderr)
    assert [attempt.code for attempt in attempts] == [7, 7]
    assert attempts[0].message.startswith("Failed to connect to 127.0.0.1 port 3999")


def test_parse_attempts_ignores_the_boilerplate_under_a_60():
    stderr = ("curl: (60) SSL certificate problem: self-signed certificate\n"
              "More details here: https://curl.se/docs/sslcerts.html\n"
              "\n"
              "curl failed to verify the legitimacy of the server\n")
    attempts = parse_attempts(stderr)
    assert len(attempts) == 1
    assert attempts[0].code == 60
    assert attempts[0].message == "SSL certificate problem: self-signed certificate"
    assert parse_attempts("") == []


@pytest.mark.parametrize("code,expected", [(0, "done"), (52, "retry"), (56, "retry"),
                                           (7, "retry"), (18, "retry"), (35, "retry"),
                                           (28, "retry"), (60, "stop"), (58, "stop"),
                                           (22, "stop"), (6, "stop"), (99, "stop")])
def test_retry_plan(code, expected):
    assert retry_plan(code, attempts_used=1, max_attempts=3) == expected


def test_retry_plan_stops_on_the_three_permanent_failures():
    for code in (22, 58, 60):
        entry = classify(code)
        assert entry.permanent is True, code
        assert entry.retried_by == "--retry-all-errors", code
        assert retry_plan(code, attempts_used=1, max_attempts=3) == "stop", code
    for code in (7, 18, 28, 35, 52, 56):
        assert classify(code).permanent is False, code
        assert retry_plan(code, attempts_used=1, max_attempts=3) == "retry", code


def test_shell_wrapper_stops_after_one_attempt_on_permanent_exits(tmp_path):
    calls = tmp_path / "calls.txt"
    stub = tmp_path / "curl"
    stub.write_text("#!/usr/bin/env bash\n"
                    f"echo call >> {shlex.quote(str(calls))}\n"
                    "exit \"${STUB_EXIT:-52}\"\n")
    stub.chmod(0o755)
    script = ROOT / "probes" / "example_retry.sh"
    base = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}")
    for code in (22, 58, 60):
        calls.write_text("")
        done = subprocess.run(["bash", str(script), "http://127.0.0.1:9/", "3"],
                              capture_output=True, text=True,
                              env=dict(base, STUB_EXIT=str(code)))
        assert done.returncode == code, code
        assert calls.read_text().count("call") == 1, code
    calls.write_text("")
    done = subprocess.run(["bash", str(script), "http://127.0.0.1:9/", "3"],
                          capture_output=True, text=True,
                          env=dict(base, STUB_EXIT="0"))
    assert done.returncode == 0
    assert calls.read_text().count("call") == 1
    calls.write_text("")
    done = subprocess.run(["bash", str(script), "http://127.0.0.1:9/", "2"],
                          capture_output=True, text=True,
                          env=dict(base, STUB_EXIT="52"))
    assert done.returncode == 52
    assert calls.read_text().count("call") == 2


def test_retry_plan_stops_when_the_attempts_are_used_up():
    assert retry_plan(52, attempts_used=3, max_attempts=3) == "stop"
    assert retry_plan(52, attempts_used=2, max_attempts=3) == "retry"
    assert retry_plan(0, attempts_used=3, max_attempts=3) == "done"


def test_curl_retry_flag_names_the_narrowest_flag_measured():
    assert curl_retry_flag(7) == "--retry-connrefused"
    for code in (18, 22, 35, 52, 56, 58, 60):
        assert curl_retry_flag(code) == "--retry-all-errors"
    assert curl_retry_flag(28) is None
    assert curl_retry_flag(6) is None
    assert curl_retry_flag(99) is None


def test_the_flag_constant_is_what_the_module_returns():
    assert curlguard.RETRY_CONNREFUSED == "--retry-connrefused"
    assert curlguard.RETRY_ALL_ERRORS == "--retry-all-errors"
    assert curlguard.RETRY_PLAIN == "--retry"
