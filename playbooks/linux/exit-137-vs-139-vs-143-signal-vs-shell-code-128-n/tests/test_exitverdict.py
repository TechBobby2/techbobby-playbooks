import asyncio
import signal
import sys

import pytest

import exitverdict as ev

PY = sys.executable


def test_ok_and_plain_failures():
    ok = ev.classify(0)
    assert (ok.kind, ok.action, ok.shell_code, ok.signal) == ("ok", "none", 0, None)
    one = ev.classify(1)
    assert (one.kind, one.action, one.returncode, one.shell_code) == \
        ("exit_failure", "inspect_exit_code", 1, 1)
    assert "status 1" in one.detail


def test_positive_137_is_an_exit_not_a_signal():
    verdict = ev.classify(137)
    assert verdict.kind == "exit_failure"
    assert verdict.signal is None
    assert verdict.returncode == 137
    assert verdict.shell_code == 137
    assert "exited by itself" in verdict.detail
    assert "exit(137)" not in verdict.detail  # the hint talks about the shell's 137
    assert "128+9" in verdict.detail


@pytest.mark.parametrize("code,needle", [(124, "timeout"), (126, "cannot be executed"),
                                           (127, "not found")])
def test_shell_exit_hints(code, needle):
    verdict = ev.classify(code)
    assert verdict.kind == "exit_failure"
    assert needle in verdict.detail


def test_sigkill_without_oom_evidence():
    verdict = ev.classify(-9)
    assert (verdict.kind, verdict.action, verdict.signal, verdict.name) == \
        ("sigkill", "find_sender", 9, "SIGKILL")
    assert verdict.shell_code == 137
    assert verdict.ambiguous_shell_code is False
    assert "cannot be caught" in verdict.detail
    assert "memory.events" in verdict.detail


def test_sigkill_with_oom_evidence():
    verdict = ev.classify(-9, oom_kill_delta=1)
    assert (verdict.kind, verdict.action) == ("oom_kill", "fix_memory_then_retry")
    assert "oom_kill rose by 1" in verdict.detail
    assert verdict.shell_code == 137


def test_sigsegv_and_core_flag():
    plain = ev.classify(-11)
    assert (plain.kind, plain.action, plain.signal) == ("sigsegv", "debug_crash", 11)
    assert plain.core_dumped is False
    assert plain.shell_code == 139
    cored = ev.classify(-11, core_dumped=True)
    assert cored.core_dumped is True
    assert cored.kind == "sigsegv"


def test_sigterm_is_the_unhandled_case():
    verdict = ev.classify(-15)
    assert (verdict.kind, verdict.action, verdict.signal) == \
        ("sigterm", "check_shutdown_handler", 15)
    assert verdict.shell_code == 143
    assert "non-negative returncode" in verdict.detail


@pytest.mark.parametrize("signum", [3, 6])
def test_other_core_signals(signum):
    verdict = ev.classify(-signum)
    assert verdict.kind == "core_dump"
    assert verdict.action == "debug_crash"
    assert verdict.signal == signum


def test_other_signal_and_unknown_signal():
    sigint = ev.classify(-2)
    assert (sigint.kind, sigint.signal, sigint.name, sigint.shell_code) == \
        ("other_signal", 2, "SIGINT", 130)
    odd = ev.classify(-99)
    assert odd.kind == "other_signal"
    assert odd.name == "SIG99"


def test_shell_only_signal_codes_are_ambiguous():
    killed = ev.classify(137, shell_only=True)
    assert (killed.kind, killed.action, killed.signal) == ("sigkill", "find_sender", 9)
    assert killed.ambiguous_shell_code is True
    assert "exit(137)" in killed.detail
    assert ev.classify(143, shell_only=True).kind == "sigterm"
    assert ev.classify(139, shell_only=True).kind == "sigsegv"
    assert ev.classify(130, shell_only=True).kind == "other_signal"
    assert ev.classify(124, shell_only=True).kind == "exit_failure"
    assert ev.classify(0, shell_only=True).kind == "ok"
    cored = ev.classify(139, shell_only=True, core_dumped=True)
    assert cored.core_dumped is True and cored.kind == "sigsegv"


def test_invalid_arguments():
    with pytest.raises(ValueError):
        ev.classify(-200)
    with pytest.raises(ValueError):
        ev.classify(300)
    with pytest.raises(ValueError):
        ev.classify(-9, oom_kill_delta=-1)
    with pytest.raises(ValueError):
        ev.classify(0, core_dumped=True)
    with pytest.raises(ValueError):
        ev.classify(137, core_dumped=True)
    with pytest.raises(ValueError):
        ev.classify(1, shell_only=True, core_dumped=True)
    with pytest.raises(ValueError):
        ev.shell_code_of("x")
    with pytest.raises(ValueError):
        ev.shell_code_of(256)
    with pytest.raises(ValueError):
        ev.shell_code_of(-128)          # 128 + 128 would be 256, not a shell code
    with pytest.raises(ValueError):
        ev.shell_code_of(-255)
    with pytest.raises(ValueError):
        ev.shell_code_of(300, shell_only=True)
    assert ev.shell_code_of(137, shell_only=True) == 137
    assert ev.shell_code_of(-1) == 129
    assert ev.shell_code_of(-127) == 255
    assert ev.shell_code_of(0) == 0


def test_classify_wait_status():
    assert ev.classify_wait_status(0).kind == "ok"
    assert ev.classify_wait_status(1 << 8).returncode == 1
    killed = ev.classify_wait_status(9)
    assert (killed.kind, killed.signal, killed.shell_code, killed.core_dumped) == \
        ("sigkill", 9, 137, False)
    cored = ev.classify_wait_status(11 | 0x80)
    assert (cored.kind, cored.signal, cored.shell_code, cored.core_dumped) == \
        ("sigsegv", 11, 139, True)
    assert ev.classify_wait_status(15).kind == "sigterm"
    assert ev.classify_wait_status(0x7F).kind == "unknown"
    with pytest.raises(ValueError):
        ev.classify_wait_status(-1)
    with pytest.raises(ValueError):
        ev.classify_wait_status("9")


def test_memory_events_parsing():
    text = "low 0\nhigh 0\nmax 0\noom 2\noom_kill 1\noom_group_kill 0\n"
    events = ev.parse_memory_events(text)
    assert events == {"low": 0, "high": 0, "max": 0, "oom": 2, "oom_kill": 1,
                      "oom_group_kill": 0}
    assert ev.oom_kill_delta(events, {"oom_kill": 2}) == 1
    assert ev.oom_kill_delta({"oom_kill": 3}, {"oom_kill": 3}) == 0
    assert ev.parse_memory_events("garbage\n") == {}


def test_guarded_exception_boundary():
    sample = ev.classify(0)
    assert ev.guarded(lambda: sample) is sample

    def missing():
        raise FileNotFoundError(2, "No such file or directory")

    def timeout():
        raise TimeoutError("deadline")

    def broken():
        raise RuntimeError("boom")

    assert ev.guarded(missing).kind == "spawn_error"
    assert ev.guarded(missing).action == "fix_command"
    assert ev.guarded(timeout).kind == "timeout"
    assert ev.guarded(timeout).timed_out is True
    assert ev.guarded(broken).kind == "unknown"
    assert "RuntimeError" in ev.guarded(broken).detail

    def interrupted():
        raise KeyboardInterrupt

    def cancelled():
        raise asyncio.CancelledError

    with pytest.raises(KeyboardInterrupt):
        ev.guarded(interrupted)
    with pytest.raises(asyncio.CancelledError):
        ev.guarded(cancelled)


def test_run_watched_normal_endings():
    ok = ev.run_watched([PY, "-c", "print('hi')"], capture_output=True, text=True)
    assert (ok.kind, ok.returncode, ok.timed_out) == ("ok", 0, False)
    failed = ev.run_watched([PY, "-c", "import sys; sys.exit(3)"])
    assert (failed.kind, failed.returncode, failed.shell_code) == ("exit_failure", 3, 3)
    segv = ev.run_watched([PY, "-c", "import ctypes; ctypes.string_at(0)"])
    assert (segv.kind, segv.signal, segv.shell_code) == ("sigsegv", 11, 139)


def test_run_watched_timeout_sends_term_then_kill():
    slow = [PY, "-c", "import time; time.sleep(5)"]
    verdict = ev.run_watched(slow, timeout=0.05, term_grace=0.3, capture_output=True)
    assert (verdict.kind, verdict.timed_out) == ("timeout", True)
    assert (verdict.signal, verdict.shell_code) == (15, 143)
    assert "deadline fired" in verdict.detail
    assert "SIGTERM was sent" in verdict.detail
    assert "SIGKILL followed" not in verdict.detail

    stubborn = [PY, "-c",
                "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                "time.sleep(5)"]
    killed = ev.run_watched(stubborn, timeout=0.05, term_grace=0.1)
    assert (killed.kind, killed.timed_out) == ("timeout", True)
    assert (killed.signal, killed.shell_code) == (9, 137)
    assert "SIGKILL followed" in killed.detail


class _GoneAtDeadline:
    """A child that has already ended when the wrapper's deadline is handled."""

    returncode = -15

    def __init__(self, *args, **kwargs):
        pass

    def communicate(self, timeout=None):
        if timeout is not None:
            raise ev.subprocess.TimeoutExpired("cmd", timeout)
        return ("", "")

    def send_signal(self, sig):
        raise ProcessLookupError(3, "No such process")

    def kill(self):
        raise ProcessLookupError(3, "No such process")

    def poll(self):
        return -15

    def wait(self):
        return -15


def test_run_watched_timeout_where_the_child_ended_on_its_own(monkeypatch):
    monkeypatch.setattr(ev.subprocess, "Popen", _GoneAtDeadline)
    verdict = ev.run_watched([PY, "-c", "pass"], timeout=0.05, term_grace=0.1)
    assert (verdict.kind, verdict.timed_out) == ("timeout", True)
    assert verdict.returncode == -15
    assert "already ended" in verdict.detail


def test_run_watched_spawn_error_and_base_exception(monkeypatch):
    missing = ev.run_watched(["/definitely/not/a/binary-xyz"])
    assert missing.kind == "spawn_error"
    assert missing.action == "fix_command"

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(ev.subprocess, "Popen", interrupted)
    with pytest.raises(KeyboardInterrupt):
        ev.run_watched([PY, "-c", "pass"])


def test_kinds_constant_has_every_kind_used():
    assert len(ev.KINDS) == len(set(ev.KINDS))
    assert ev.KINDS == ("ok", "exit_failure", "sigkill", "oom_kill", "sigsegv", "core_dump",
                        "sigterm", "other_signal", "timeout", "spawn_error", "unknown")
    assert ev.name_of(signal.SIGKILL) == "SIGKILL"
