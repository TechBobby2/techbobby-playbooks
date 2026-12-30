"""A live re-run of a few recorded rules on the host that runs the tests.

The recorded numbers come from one host (CPython 3.12.16). Here the assertions are the
rules the playbook states: a mixed pair raises TypeError on ordering and returns False on
equality, utcnow().timestamp() is off by the host's UTC offset under TZ=Asia/Seoul, London
is exact in December and -3,600 s in July, the quick fix switches the script from exit 1 to
exit 0, tzguard.py's exit codes separate the cases, a literal Z in strptime is naive, the
default sqlite3 converter drops the offset, and a DST fold pair is -3,600 s for diagnose()
where CPython's own subtraction returns 0 s.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
from zoneinfo import ZoneInfo

import pytest

import tzguard

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
UTC = dt.timezone.utc
NAIVE = dt.datetime(2026, 12, 30, 12, 0, 0)
AWARE = dt.datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)


def _env(**extra: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env.update(extra)
    return env


def _run(args: list[str], **extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=60,
                          env=_env(**extra))


def test_live_mixed_pair_outcomes():
    with pytest.raises(TypeError) as exc:
        _ = NAIVE < AWARE
    assert str(exc.value) == "can't compare offset-naive and offset-aware datetimes"
    assert (NAIVE == AWARE) is False
    assert (NAIVE in [AWARE]) is False
    with pytest.raises(KeyError):
        _ = {AWARE: "aware"}[NAIVE]


def test_live_utcnow_timestamp_under_seoul():
    done = _run([sys.executable, "-W", "ignore", str(SANDBOX / "tz_driver.py"), "Asia/Seoul"],
                TZ="Asia/Seoul")
    assert done.returncode == 0, done.stderr[-300:]
    row = json.loads(done.stdout)
    assert row["error_s"] == -32400
    assert row["summer_error_s"] == -32400


def test_live_london_is_exact_in_december_and_minus_3600_in_july():
    done = _run([sys.executable, "-W", "ignore", str(SANDBOX / "tz_driver.py"),
                 "Europe/London"], TZ="Europe/London")
    assert done.returncode == 0, done.stderr[-300:]
    row = json.loads(done.stdout)
    assert row["error_s"] == 0
    assert row["summer_error_s"] == -3600


def test_live_quick_fix_before_and_after():
    before = _run([sys.executable, str(SANDBOX / "snippet_before.py")], TZ="UTC")
    assert before.returncode == 1
    assert before.stderr.strip().splitlines()[-1] == (
        "TypeError: can't compare offset-naive and offset-aware datetimes")
    after = _run([sys.executable, str(SANDBOX / "snippet_after.py")], TZ="UTC")
    assert after.returncode == 0
    assert after.stdout.strip() == "expired: False"


def test_live_tzguard_cli_exit_codes():
    rows = [
        (["--a", "2026-12-30T12:00:00Z", "--b", "2026-12-30T12:00:00+09:00"], 0),
        (["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00Z"], 2),
        (["--a", "2026-12-30T12:00:00"], 3),
        (["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00", "--assume-hours", "9"], 0),
        (["--a", "not-a-date"], 1),
    ]
    for args, expected in rows:
        done = _run([sys.executable, str(SANDBOX / "tzguard.py"), *args])
        assert done.returncode == expected, (args, done.returncode, done.stderr[-200:])


def test_live_strptime_literal_z_is_naive():
    literal = dt.datetime.strptime("2026-12-30T12:00:00Z", "%Y-%m-%dT%H:%M:%SZ")
    assert literal.tzinfo is None
    percent = dt.datetime.strptime("2026-12-30T12:00:00Z", "%Y-%m-%dT%H:%M:%S%z")
    assert percent.utcoffset() == dt.timedelta(0)
    parsed = dt.datetime.fromisoformat("2026-12-30T12:00:00Z")
    assert parsed.utcoffset() == dt.timedelta(0)


def test_live_sqlite_default_converter_drops_the_offset():
    script = (
        "import sqlite3\n"
        "from datetime import datetime, timezone\n"
        "for us in (0, 5):\n"
        "    con = sqlite3.connect(':memory:', detect_types=sqlite3.PARSE_DECLTYPES)\n"
        "    con.execute('CREATE TABLE t (at TIMESTAMP)')\n"
        "    con.execute('INSERT INTO t (at) VALUES (?)',\n"
        "                (datetime(2026, 12, 30, 12, 0, 0, us, tzinfo=timezone.utc),))\n"
        "    try:\n"
        "        row = con.execute('SELECT at FROM t').fetchone()[0]\n"
        "        print(us, 'returned', row.isoformat(), row.tzinfo)\n"
        "    except ValueError as exc:\n"
        "        print(us, 'ValueError', exc)\n"
        "    con.close()\n"
    )
    done = _run([sys.executable, "-W", "ignore", "-c", script], TZ="UTC")
    assert done.returncode == 0, done.stderr[-300:]
    lines = done.stdout.strip().splitlines()
    assert lines[0] == (
        "0 ValueError invalid literal for int() with base 10: b'00+00'")
    assert lines[1] == "5 returned 2026-12-30T12:00:00.000005 None"


def test_live_safe_sqlite_adapter_round_trip():
    done = _run([sys.executable, str(SANDBOX / "safe_sqlite.py")], TZ="UTC")
    assert done.returncode == 0, done.stderr[-300:]
    assert done.stdout.strip().splitlines() == [
        "stored: 2026-12-30T12:00:00+00:00",
        "read back: 2026-12-30T12:00:00+00:00 tzinfo: UTC",
    ]


def test_live_dst_fold_pair():
    ny = ZoneInfo("America/New_York")
    first = dt.datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=0)
    second = dt.datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=1)
    assert first - second == dt.timedelta(0)
    assert tzguard.diagnose(first, second)["delta_seconds"] == -3600.0
    assert tzguard.compare(first, second) == -1
