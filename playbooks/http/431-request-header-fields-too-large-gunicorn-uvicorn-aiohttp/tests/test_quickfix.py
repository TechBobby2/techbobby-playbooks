"""The quick-fix snippet: one line per profile, and a maybe on the undecided h11 buffer."""
from __future__ import annotations

import pathlib
import subprocess
import sys
import types

import headroom

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
QUICKFIX = SANDBOX / "quickfix.py"
MODULE = SANDBOX / "headroom.py"


def run_quickfix() -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(QUICKFIX)], cwd=str(SANDBOX),
                          capture_output=True, text=True, timeout=30)


def fake_headroom(verdicts: list[dict]) -> types.ModuleType:
    module = types.ModuleType("headroom")
    module.wire_sizes = lambda *args: {"total": 1}
    module.evaluate_all = lambda sizes: verdicts
    return module


def run_with(verdicts: list[dict], capsys) -> str:
    saved = sys.modules.get("headroom")
    sys.modules["headroom"] = fake_headroom(verdicts)
    try:
        exec(compile(QUICKFIX.read_text(encoding="utf-8"), str(QUICKFIX), "exec"), {})
    finally:
        if saved is None:
            del sys.modules["headroom"]
        else:
            sys.modules["headroom"] = saved
    return capsys.readouterr().out


def test_quickfix_prints_one_line_per_profile():
    done = run_quickfix()
    assert done.returncode == 0, done.stderr
    lines = done.stdout.strip().splitlines()
    assert len(lines) == len(headroom.LIMITS) == 7
    assert [line.split()[0] for line in lines] == list(headroom.LIMITS)


def test_quickfix_reports_the_over_budget_profiles():
    out = run_quickfix().stdout
    assert "gunicorn 431 field" in out
    assert "gunicorn_asgi 431 field" in out
    assert "aiohttp 400 field_value" in out
    assert "http_server ok" in out
    assert "uvicorn_httptools ok" in out
    assert "gunicorn_uvicorn_worker ok" in out
    assert "uvicorn_h11 ok" in out


def test_quickfix_marks_an_undecided_h11_result_as_maybe(capsys):
    out = run_with([{"profile": "uvicorn_h11", "ok": None, "code": 400,
                     "dimension": "total"}], capsys)
    assert out.strip() == "uvicorn_h11 maybe 400 total"


def test_quickfix_leaves_a_settled_refusal_without_maybe(capsys):
    out = run_with([{"profile": "gunicorn", "ok": False, "code": 431,
                     "dimension": "field"}], capsys)
    assert out.strip() == "gunicorn 431 field"


def test_headroom_cli_prints_maybe_for_an_over_buffer_h11_request():
    done = subprocess.run([sys.executable, str(MODULE), "--total", "20000", "--profile",
                           "uvicorn_h11"], capture_output=True, text=True, timeout=30)
    assert "maybe 400" in done.stdout
    assert done.returncode == 0


def test_quickfix_imports_wire_sizes_and_evaluate_all_from_headroom():
    source = QUICKFIX.read_text(encoding="utf-8")
    assert "from headroom import evaluate_all, wire_sizes" in source
    compile(source, str(QUICKFIX), "exec")
