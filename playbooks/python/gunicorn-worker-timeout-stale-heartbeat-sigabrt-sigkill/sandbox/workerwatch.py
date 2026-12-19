"""workerwatch - read a gunicorn error log and say what each WORKER TIMEOUT became.

Written against the log lines Gunicorn 27.0.1 and UvicornWorker 0.54.0 print: every line
that names a worker pid is turned into an event, and the events are collected into one
story per worker. A story ends one of these ways:

    timeout_clean_exit   WORKER TIMEOUT, then "Worker exiting (pid: N)" with no signal line
                         (the stock sync worker: SIGABRT handler raises SystemExit(1), the
                         exit status is 0, and the client gets a 500 if headers were unsent)
    timeout_sigabrt      WORKER TIMEOUT, then "Worker (pid: N) was sent SIGABRT!"
                         (UvicornWorker resets SIGABRT to its default action)
    timeout_sigkill      WORKER TIMEOUT, then "Worker (pid: N) was sent SIGKILL!"
                         (the worker ignored SIGABRT; the next one-second tick kills it)
    timeout_exit_code    WORKER TIMEOUT, then "Worker (pid: N) exited with code K."
    timeout_unresolved   WORKER TIMEOUT with nothing after it in the lines given
    boot_failure         "exited with code 3." and "Reason: Worker failed to boot."
    sigkill_shutdown     "was sent SIGKILL!" with no WORKER TIMEOUT before it
                         (a shutdown that outlived --graceful-timeout)
    exited               an exit code without a timeout before it
    clean_exit           "Worker exiting" without a timeout before it
    running              a boot with nothing after it

The audit_settings() half compares a few settings with the work they have to cover.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

LINE = re.compile(
    r"^\[(?P<ts>[^\]]+)\] \[(?P<pid>\d+)\] \[(?P<level>[A-Z]+)\] (?P<msg>.*)$")
TIMEOUT = re.compile(r"WORKER TIMEOUT \(pid:(\d+)\)")
BOOTING = re.compile(r"Booting worker with pid: (\d+)")
SENT = re.compile(r"Worker \(pid:(\d+)\) was sent (SIG[A-Z0-9]+)!")
EXITED = re.compile(r"Worker \(pid:(\d+)\) exited with code (\d+)\.")
EXITING = re.compile(r"Worker exiting \(pid: (\d+)\)")
BOOT_FAILURE = "Worker failed to boot."

# The arbiter calls murder_workers() once per wait_for_signals(timeout=1.0) turn, and
# UvicornWorker's only heartbeat is the callback uvicorn's on_tick fires every tenth
# 0.1 s tick (measured 1,002.9 ms on uvicorn 0.54.0).
TICK_S = 1.0
UVICORN_NOTIFY_S = 1.003


@dataclass(frozen=True)
class Event:
    index: int
    ts: str
    pid: int
    level: str
    msg: str
    kind: str
    worker: int | None = None
    detail: str | None = None


@dataclass
class Story:
    pid: int
    boot: Event | None = None
    timeout: Event | None = None
    aftermath: Event | None = None
    outcome: str = "running"


@dataclass(frozen=True)
class Finding:
    code: str
    message: str


def parse_line(index: int, line: str) -> Event | None:
    """One gunicorn log line, or None when it is a traceback line or something else."""
    match = LINE.match(line.rstrip("\n"))
    if match is None:
        return None
    msg = match.group("msg")
    kind, worker, detail = "other", None, None
    if (found := TIMEOUT.search(msg)):
        kind, worker = "timeout", int(found.group(1))
    elif (found := BOOTING.search(msg)):
        kind, worker = "boot", int(found.group(1))
    elif (found := SENT.search(msg)):
        kind, worker, detail = "signal", int(found.group(1)), found.group(2)
    elif (found := EXITED.search(msg)):
        kind, worker, detail = "exit_code", int(found.group(1)), found.group(2)
    elif (found := EXITING.search(msg)):
        kind, worker = "exiting", int(found.group(1))
    elif BOOT_FAILURE in msg:
        kind = "boot_failure"
    elif "Shutting down: Master" in msg:
        kind = "shutdown"
    return Event(index=index, ts=match.group("ts"), pid=int(match.group("pid")),
                 level=match.group("level"), msg=msg, kind=kind, worker=worker, detail=detail)


def parse(lines: Iterable[str]) -> list[Event]:
    """Every recognised line, in order, indexed by its position in the input."""
    events = []
    for index, line in enumerate(lines):
        event = parse_line(index, line)
        if event is not None:
            events.append(event)
    return events


def stories(events: list[Event]) -> list[Story]:
    """One Story per worker pid, in the order the workers booted."""
    by_pid: dict[int, Story] = {}
    boot_failure: Story | None = None

    def story(pid: int) -> Story:
        if pid not in by_pid:
            by_pid[pid] = Story(pid=pid)
        return by_pid[pid]

    for event in events:
        if event.kind == "boot":
            item = story(event.worker)
            item.boot = event
        elif event.kind == "timeout":
            story(event.worker).timeout = event
        elif event.kind in ("signal", "exit_code", "exiting") and event.worker is not None:
            item = story(event.worker)
            if event.kind == "signal" and event.detail == "SIGKILL" and item.timeout is None:
                item.aftermath = event
                item.outcome = "sigkill_shutdown"
                continue
            if event.kind == "signal" and event.detail == "SIGTERM" and item.timeout is None:
                # SIGTERM is the expected signal of a graceful stop; it is not an ending.
                continue
            if item.timeout is not None:
                if item.outcome.startswith("timeout_"):
                    continue
                item.aftermath = event
                if event.kind == "signal" and event.detail == "SIGABRT":
                    item.outcome = "timeout_sigabrt"
                elif event.kind == "signal" and event.detail == "SIGKILL":
                    item.outcome = "timeout_sigkill"
                elif event.kind == "exit_code":
                    item.outcome = "timeout_exit_code"
                else:
                    item.outcome = "timeout_clean_exit"
            elif event.kind == "exit_code" and event.detail == "3":
                item.aftermath = event
                item.outcome = "boot_failure"
                boot_failure = item
            elif event.kind == "exit_code":
                item.aftermath = event
                item.outcome = "exited"
            elif event.kind == "exiting":
                item.aftermath = event
                item.outcome = "clean_exit"
        elif event.kind == "boot_failure" and boot_failure is not None:
            boot_failure.aftermath = boot_failure.aftermath or event
            boot_failure.outcome = "boot_failure"

    for item in by_pid.values():
        if item.outcome == "running" and item.timeout is not None:
            item.outcome = "timeout_unresolved"
    return list(by_pid.values())


def counts(items: list[Story]) -> dict[str, int]:
    """How many stories ended each way, zero included."""
    tally: dict[str, int] = {}
    for item in items:
        tally[item.outcome] = tally.get(item.outcome, 0) + 1
    return tally


def audit_settings(*, timeout: int, graceful_timeout: int, worker_class: str = "sync",
                   longest_request_s: float = 0.0,
                   longest_block_s: float = 0.0) -> list[Finding]:
    """Compare the timers with the work they have to cover.

    longest_request_s is the longest single request the application expects.
    longest_block_s is the longest single call that holds the GIL without releasing it: a
    blocking call in UvicornWorker's event loop, or a C extension call in a gthread worker.
    """
    name = worker_class.rsplit(".", 1)[-1]
    findings: list[Finding] = []
    if timeout == 0:
        findings.append(Finding(
            "timeout_disabled",
            "timeout 0 disables the arbiter's heartbeat check for every worker: a worker "
            "that stops touching its heartbeat file is never replaced."))
    elif name == "UvicornWorker":
        if timeout <= 1:
            findings.append(Finding(
                "uvicorn_cadence",
                f"UvicornWorker notifies every tenth 0.1 s loop tick (measured "
                f"{UVICORN_NOTIFY_S * 1000:,.1f} ms), so --timeout {timeout} is shorter than "
                "the heartbeat itself and a healthy idle worker can be killed."))
        if longest_block_s >= timeout:
            findings.append(Finding(
                "blocking_exceeds_timeout",
                f"a blocking call of {longest_block_s:g} s stops UvicornWorker's heartbeat; "
                f"with --timeout {timeout} the next arbiter tick after {timeout} s aborts it "
                "(the last heartbeat can already be up to one cadence old)."))
    elif name == "gthread" and longest_block_s >= timeout:
        findings.append(Finding(
            "blocking_exceeds_timeout",
            f"a call that holds the GIL for {longest_block_s:g} s stops the gthread main "
            f"loop's notify(): with --timeout {timeout} the arbiter sends SIGABRT, which "
            "cannot run while the GIL is held, and SIGKILL one tick later (measured: no "
            "SIGABRT line, SIGKILL about one tick after the timeout line)."))
    elif name == "sync" and longest_request_s >= timeout:
        findings.append(Finding(
            "request_exceeds_timeout",
            f"a {longest_request_s:g} s request holds the sync worker's heartbeat still and "
            f"--timeout {timeout} aborts it: the kill needs one arbiter tick ({TICK_S:g} s) "
            "to land between the setting and the end of the request."))
    if graceful_timeout < longest_request_s:
        findings.append(Finding(
            "graceful_below_request",
            f"--graceful-timeout {graceful_timeout} is shorter than a "
            f"{longest_request_s:g} s request: a SIGTERM deploy sends SIGKILL at the "
            "graceful-timeout mark and the client's connection closes there."))
    return findings
