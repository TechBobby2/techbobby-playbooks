from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest

import tzguard

UTC = dt.timezone.utc
KST = dt.timezone(dt.timedelta(hours=9))
NAIVE = dt.datetime(2026, 12, 30, 12, 0, 0)
AWARE = dt.datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)
AWARE_KST = dt.datetime(2026, 12, 30, 21, 0, 0, tzinfo=KST)


def test_awareness_names_both_kinds():
    assert tzguard.awareness(NAIVE) == "naive"
    assert tzguard.awareness(AWARE) == "aware"
    assert tzguard.is_aware(AWARE_KST)


def test_require_aware_raises_on_naive():
    with pytest.raises(ValueError, match="is naive: attach a timezone"):
        tzguard.require_aware(NAIVE, "expires_at")


def test_require_aware_returns_the_same_object():
    assert tzguard.require_aware(AWARE) is AWARE


def test_to_utc_refuses_a_naive_value_without_assume():
    with pytest.raises(ValueError, match="refusing to guess"):
        tzguard.to_utc(NAIVE)


def test_to_utc_applies_the_assumed_zone():
    assert tzguard.to_utc(NAIVE, KST) == dt.datetime(2026, 12, 30, 3, 0, tzinfo=UTC)


def test_to_utc_converts_aware_values():
    assert tzguard.to_utc(AWARE_KST) == AWARE


def test_timestamp_of_the_same_instant_is_equal():
    assert tzguard.timestamp_utc(AWARE_KST) == tzguard.timestamp_utc(AWARE)


def test_timestamp_is_the_recorded_epoch():
    assert tzguard.timestamp_utc(AWARE) == 1798632000.0


def test_compare_orders_by_instant_not_wall_clock():
    earlier = dt.datetime(2026, 12, 30, 11, 0, 0, tzinfo=UTC)
    assert tzguard.compare(earlier, AWARE_KST) == -1
    assert tzguard.compare(AWARE, AWARE_KST) == 0


def test_compare_uses_assume_when_given():
    assert tzguard.compare(NAIVE, AWARE, UTC) == 0
    assert tzguard.compare(NAIVE, AWARE, KST) == -1


def test_parse_utc_accepts_z_and_offsets():
    assert tzguard.parse_utc("2026-12-30T12:00:00Z") == AWARE
    assert tzguard.parse_utc("2026-12-30T21:00:00+09:00") == AWARE


def test_parse_utc_rejects_a_naive_string():
    with pytest.raises(ValueError, match="text is naive"):
        tzguard.parse_utc("2026-12-30T12:00:00")


def test_diagnose_mixed_pair():
    report = tzguard.diagnose(NAIVE, AWARE)
    assert report["verdict"] == "mixed"
    assert report["delta_seconds"] is None
    assert "==" in report["message"]


def test_diagnose_both_aware_delta():
    report = tzguard.diagnose(AWARE, AWARE_KST)
    assert report["verdict"] == "both-aware"
    assert report["delta_seconds"] == 0.0


def test_diagnose_both_naive_still_subtracts():
    report = tzguard.diagnose(NAIVE, dt.datetime(2026, 12, 30, 10, 0, 0))
    assert report["verdict"] == "both-naive"
    assert report["delta_seconds"] == 7200.0


def test_describe_reports_offset():
    assert tzguard.describe(AWARE_KST)["offset_seconds"] == 32400
    assert tzguard.describe(NAIVE)["tzinfo"] == "None"


def test_cli_mixed_exit_code(capsys):
    code = tzguard.main(["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00Z"])
    assert code == tzguard.EXIT_MIXED
    assert capsys.readouterr().out.startswith("mixed:")


def test_cli_assumed_pair_exit_code(capsys):
    code = tzguard.main(["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00",
                         "--assume-hours", "9"])
    assert code == tzguard.EXIT_OK
    assert "a - b = 0 s" in capsys.readouterr().out


def test_cli_json_pair(capsys):
    code = tzguard.main(["--a", "2026-12-30T12:00:00Z", "--b", "2026-12-30T12:00:00+09:00",
                         "--json"])
    assert code == tzguard.EXIT_OK
    payload = capsys.readouterr().out
    assert '"delta_seconds": 32400.0' in payload
    assert '"verdict": "both-aware"' in payload


def test_cli_single_naive_exit_code():
    assert tzguard.main(["--a", "2026-12-30T12:00:00"]) == tzguard.EXIT_NAIVE


def test_cli_bad_input_exit_code(capsys):
    assert tzguard.main(["--a", "not-a-date"]) == tzguard.EXIT_INPUT
    assert "input:" in capsys.readouterr().err


def test_diagnose_respects_a_dst_fold():
    ny = ZoneInfo("America/New_York")
    first = dt.datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=0)
    second = dt.datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=1)
    assert (first - second) == dt.timedelta(0)      # CPython compares wall clocks
    report = tzguard.diagnose(first, second)
    assert report["verdict"] == "both-aware"
    assert report["delta_seconds"] == -3600.0
    assert tzguard.compare(first, second) == -1
    assert tzguard.to_utc(first).isoformat() == "2026-11-01T05:30:00+00:00"
    assert tzguard.to_utc(second).isoformat() == "2026-11-01T06:30:00+00:00"


def test_to_utc_with_zoneinfo_respects_fold():
    ny = ZoneInfo("America/New_York")
    naive = dt.datetime(2026, 11, 1, 1, 30)
    assert tzguard.to_utc(naive, ny).isoformat() == "2026-11-01T05:30:00+00:00"
    assert tzguard.to_utc(naive.replace(fold=1), ny).isoformat() == "2026-11-01T06:30:00+00:00"


def test_is_aware_rejects_a_date_with_typeerror():
    with pytest.raises(TypeError, match="expected datetime, got date"):
        tzguard.is_aware(dt.date(2026, 12, 30))
    with pytest.raises(TypeError, match="expected datetime, got date"):
        tzguard.to_utc(dt.date(2026, 12, 30), UTC)


def test_tzinfo_returning_none_is_naive():
    class NoneOffset(dt.tzinfo):
        def utcoffset(self, value):
            return None

        def dst(self, value):
            return None

    value = dt.datetime(2026, 12, 30, 12, 0, tzinfo=NoneOffset())
    assert tzguard.is_aware(value) is False
    assert tzguard.awareness(value) == "naive"
    assert tzguard.diagnose(value, AWARE)["verdict"] == "mixed"
    assert tzguard.to_utc(value, UTC) == AWARE
    with pytest.raises(ValueError, match="is naive"):
        tzguard.require_aware(value)


def test_to_utc_rejects_a_string_assume():
    with pytest.raises(TypeError, match="assume must be a tzinfo, got str"):
        tzguard.to_utc(NAIVE, "UTC")


def test_parse_utc_fractional_seconds_and_offsets():
    assert tzguard.parse_utc("2026-12-30T12:00:00.5Z").microsecond == 500000
    assert tzguard.parse_utc("2026-12-30T12:00:00.123456789Z").isoformat() == (
        "2026-12-30T12:00:00.123456+00:00")
    assert tzguard.parse_utc("2026-12-30T12:00:00-00:00") == AWARE
    assert tzguard.parse_utc("2026-12-30T12:00:00+09:00:30").isoformat() == (
        "2026-12-30T02:59:30+00:00")


def test_parse_utc_rejects_lowercase_z_and_a_bare_date():
    with pytest.raises(ValueError, match="Invalid isoformat"):
        tzguard.parse_utc("2026-12-30T12:00:00z")
    with pytest.raises(ValueError, match="text is naive"):
        tzguard.parse_utc("2026-12-30")


def test_describe_naive_names_no_offset():
    row = tzguard.describe(NAIVE)
    assert row["offset_seconds"] is None
    assert tzguard.describe(AWARE)["offset_seconds"] == 0


def test_cli_assume_hours_out_of_range_exits_input(capsys):
    code = tzguard.main(["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00",
                         "--assume-hours", "30"])
    assert code == tzguard.EXIT_INPUT
    assert "--assume-hours" in capsys.readouterr().err


def test_cli_both_naive_exit_code(capsys):
    code = tzguard.main(["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T13:00:00"])
    assert code == tzguard.EXIT_NAIVE
    assert capsys.readouterr().out.startswith("both-naive:")


def test_cli_usage_error_exits_input_and_never_mixed():
    assert tzguard.EXIT_INPUT != tzguard.EXIT_MIXED
    with pytest.raises(SystemExit) as exc:
        tzguard.main([])
    assert exc.value.code == tzguard.EXIT_INPUT
    with pytest.raises(SystemExit) as exc:
        tzguard.main(["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00",
                      "--assume-hours", "nine"])
    assert exc.value.code == tzguard.EXIT_INPUT
