"""Live cases against gunicorn on loopback, one server per test, stopped afterwards."""
from __future__ import annotations

import time

import gprobe
import workerwatch as ww


def lines(server: gprobe.Server) -> list[str]:
    return [event["line"] for event in server.snapshot()]


def test_live_sync_timeout_returns_500_and_a_new_worker_boots():
    server = gprobe.Server(timeout=1).start()
    try:
        server.wait_ready(timeout=15)
        first_pid = server.worker_pids()[-1]
        t0 = time.monotonic()
        response = server.get("/sleep?ms=2500", timeout=15)
        assert response["status"] == 500
        timeout_event = server.wait("WORKER TIMEOUT", timeout=4.0, after=t0)
        assert timeout_event is not None
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline and len(server.worker_pids()) < 2:
            time.sleep(0.01)
        tail = lines(server)
        story = ww.stories(ww.parse(tail))
        by_pid = {item.pid: item for item in story}
        assert by_pid[first_pid].outcome == "timeout_clean_exit"
        assert len(server.worker_pids()) == 2
    finally:
        server.stop()


def test_live_gthread_answers_the_same_request_with_200():
    server = gprobe.Server(timeout=1, threads=2).start()
    try:
        server.wait_ready(timeout=15)
        response = server.get("/sleep?ms=2500", timeout=15)
        assert response["status"] == 200
        time.sleep(0.2)
        assert "WORKER TIMEOUT" not in "\n".join(lines(server))
    finally:
        server.stop()


def test_live_ignored_sigabrt_ends_in_the_sigkill_line():
    server = gprobe.Server(timeout=1).start()
    try:
        server.wait_ready(timeout=15)
        response = server.get("/ignore-abort", timeout=15)
        assert response["error"] == "RemoteDisconnected"
        event = server.wait("was sent SIGKILL", timeout=5.0)
        assert event is not None and "Perhaps out of memory?" in event["line"]
        story = ww.stories(ww.parse(lines(server)))
        outcome = next(item.outcome for item in story if item.timeout is not None)
        assert outcome == "timeout_sigkill"
    finally:
        server.stop()
