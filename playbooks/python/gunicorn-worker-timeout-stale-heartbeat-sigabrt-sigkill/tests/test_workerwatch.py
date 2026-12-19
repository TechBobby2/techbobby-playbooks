"""workerwatch against the log shapes Gunicorn 27.0.1 and UvicornWorker 0.54.0 print."""
from __future__ import annotations

import workerwatch as ww

DEFAULT_LOG = """\
[2026-12-19 21:11:24 +0900] [69] [CRITICAL] WORKER TIMEOUT (pid:71)
[2026-12-19 21:11:24 +0900] [71] [ERROR] Error handling request GET /sleep?ms=3000
Traceback (most recent call last):
  File "/site/gunicorn/workers/base.py", line 200, in handle_abort
    sys.exit(1)
SystemExit: 1
[2026-12-19 21:11:24 +0900] [71] [INFO] Worker exiting (pid: 71)
[2026-12-19 21:11:24 +0900] [73] [INFO] Booting worker with pid: 73
"""

IGNORE_LOG = """\
[2026-12-19 21:17:04 +0900] [36] [CRITICAL] WORKER TIMEOUT (pid:38)
[2026-12-19 21:17:05 +0900] [36] [ERROR] Worker (pid:38) was sent SIGKILL! Perhaps out of memory?
[2026-12-19 21:17:05 +0900] [40] [INFO] Booting worker with pid: 40
"""

CATCH_LOG = """\
[2026-12-19 21:17:22 +0900] [66] [CRITICAL] WORKER TIMEOUT (pid:68)
[2026-12-19 21:17:22 +0900] [66] [ERROR] Worker (pid:68) exited with code 42.
[2026-12-19 21:17:22 +0900] [70] [INFO] Booting worker with pid: 70
"""

UVICORN_LOG = """\
[2026-12-19 21:19:13 +0900] [111] [CRITICAL] WORKER TIMEOUT (pid:113)
[2026-12-19 21:19:13 +0900] [111] [WARNING] Worker (pid:113) was sent SIGABRT!
[2026-12-19 21:19:13 +0900] [115] [INFO] Booting worker with pid: 115
"""

BOOT_CRASH_LOG = """\
[2026-12-19 21:19:57 +0900] [193] [INFO] Booting worker with pid: 193
[2026-12-19 21:19:57 +0900] [193] [INFO] Worker exiting (pid: 193)
[2026-12-19 21:19:57 +0900] [191] [ERROR] Worker (pid:193) exited with code 3.
[2026-12-19 21:19:57 +0900] [191] [ERROR] Shutting down: Master
[2026-12-19 21:19:57 +0900] [191] [ERROR] Reason: Worker failed to boot.
"""

SHUTDOWN_SIGKILL_LOG = """\
[2026-12-19 21:19:58 +0900] [211] [INFO] Handling signal: term
[2026-12-19 21:19:59 +0900] [211] [ERROR] Worker (pid:213) was sent SIGKILL! Perhaps out of memory?
[2026-12-19 21:19:59 +0900] [211] [INFO] Shutting down: Master
"""


def test_parse_line_ignores_traceback_lines():
    assert ww.parse_line(0, "Traceback (most recent call last):") is None
    assert ww.parse_line(1, "  File \"/x.py\", line 1") is None
    assert ww.parse_line(2, "SystemExit: 1") is None
    assert ww.parse_line(3, "[2026-12-19 21:00:00 +0900] [1] [INFO] Booting worker with pid: 2") is not None


def test_parse_line_reads_the_timeout_pid_and_kind():
    event = ww.parse_line(0, "[2026-12-19 21:11:24 +0900] [69] [CRITICAL] WORKER TIMEOUT (pid:71)")
    assert event.kind == "timeout" and event.worker == 71 and event.pid == 69
    assert event.level == "CRITICAL"


def test_parse_line_reads_signals_and_exit_codes():
    sig = ww.parse_line(0, "[t] [4] [WARNING] Worker (pid:113) was sent SIGABRT!")
    assert sig.kind == "signal" and sig.worker == 113 and sig.detail == "SIGABRT"
    code = ww.parse_line(0, "[t] [4] [ERROR] Worker (pid:68) exited with code 42.")
    assert code.kind == "exit_code" and code.worker == 68 and code.detail == "42"


def test_stock_sync_timeout_is_a_clean_exit():
    story = ww.stories(ww.parse(DEFAULT_LOG.splitlines()))
    outcomes = {item.pid: item.outcome for item in story}
    assert outcomes[71] == "timeout_clean_exit"
    assert outcomes[73] == "running"


def test_timeout_then_sigkill():
    story = ww.stories(ww.parse(IGNORE_LOG.splitlines()))
    first = next(item for item in story if item.pid == 38)
    assert first.outcome == "timeout_sigkill"
    assert first.aftermath is not None and first.aftermath.detail == "SIGKILL"


def test_timeout_then_exit_code():
    story = ww.stories(ww.parse(CATCH_LOG.splitlines()))
    first = next(item for item in story if item.pid == 68)
    assert first.outcome == "timeout_exit_code"
    assert first.aftermath.detail == "42"


def test_uvicorn_worker_dies_by_sigabrt():
    story = ww.stories(ww.parse(UVICORN_LOG.splitlines()))
    first = next(item for item in story if item.pid == 113)
    assert first.outcome == "timeout_sigabrt"


def test_boot_crash_is_not_a_timeout():
    story = ww.stories(ww.parse(BOOT_CRASH_LOG.splitlines()))
    first = next(item for item in story if item.pid == 193)
    assert first.outcome == "boot_failure"
    assert first.timeout is None


def test_sigkill_without_timeout_is_a_shutdown():
    story = ww.stories(ww.parse(SHUTDOWN_SIGKILL_LOG.splitlines()))
    first = next(item for item in story if item.pid == 213)
    assert first.outcome == "sigkill_shutdown"


def test_timeout_with_no_aftermath_is_unresolved():
    log = "[t] [4] [CRITICAL] WORKER TIMEOUT (pid:9)\n"
    story = ww.stories(ww.parse(log.splitlines()))
    assert story[0].outcome == "timeout_unresolved"


def test_sigterm_line_does_not_close_a_story():
    log = ("[t] [4] [INFO] Booting worker with pid: 5\n"
           "[t] [4] [INFO] Worker (pid:5) was sent SIGTERM!\n")
    story = ww.stories(ww.parse(log.splitlines()))
    assert story[0].outcome == "running"


def test_counts_counts_zero_outcomes_too():
    story = ww.stories(ww.parse(DEFAULT_LOG.splitlines()))
    tally = ww.counts(story)
    assert tally == {"timeout_clean_exit": 1, "running": 1}


def test_audit_flags_a_sync_request_longer_than_timeout():
    findings = ww.audit_settings(timeout=30, graceful_timeout=60, longest_request_s=45)
    assert [item.code for item in findings] == ["request_exceeds_timeout"]


def test_audit_accepts_a_sync_request_under_timeout():
    assert ww.audit_settings(timeout=30, graceful_timeout=30, longest_request_s=12) == []


def test_audit_flags_timeout_zero():
    findings = ww.audit_settings(timeout=0, graceful_timeout=30, longest_request_s=1)
    assert [item.code for item in findings] == ["timeout_disabled"]


def test_audit_flags_uvicorn_timeout_at_or_below_its_cadence():
    findings = ww.audit_settings(timeout=1, graceful_timeout=30,
                                 worker_class="uvicorn.workers.UvicornWorker")
    assert "uvicorn_cadence" in [item.code for item in findings]


def test_audit_flags_a_blocking_call_in_uvicorn():
    findings = ww.audit_settings(timeout=2, graceful_timeout=30,
                                 worker_class="uvicorn.workers.UvicornWorker",
                                 longest_block_s=3.5)
    assert [item.code for item in findings] == ["blocking_exceeds_timeout"]


def test_audit_flags_a_gil_holding_call_in_gthread():
    findings = ww.audit_settings(timeout=1, graceful_timeout=30, worker_class="gthread",
                                 longest_request_s=0.0, longest_block_s=3.8)
    assert [item.code for item in findings] == ["blocking_exceeds_timeout"]
    assert "gthread" in findings[0].message


def test_audit_accepts_gthread_io_requests_longer_than_the_timeout():
    findings = ww.audit_settings(timeout=1, graceful_timeout=30, worker_class="gthread",
                                 longest_request_s=3.0, longest_block_s=0.001)
    assert findings == []


def test_audit_flags_graceful_timeout_below_the_request():
    findings = ww.audit_settings(timeout=30, graceful_timeout=1, longest_request_s=3)
    assert [item.code for item in findings] == ["graceful_below_request"]
