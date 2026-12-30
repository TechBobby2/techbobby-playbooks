"""Run one tzguard.py edge case in a fresh child interpreter and print what it returns."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone, tzinfo
from zoneinfo import ZoneInfo

import tzguard

UTC = timezone.utc
NY = ZoneInfo("America/New_York")


class NoneOffset(tzinfo):
    def utcoffset(self, value):
        return None

    def dst(self, value):
        return None

    def tzname(self, value):
        return "NONE"


def fold_pair():
    first = datetime(2026, 11, 1, 1, 30, tzinfo=NY, fold=0)
    second = datetime(2026, 11, 1, 1, 30, tzinfo=NY, fold=1)
    return first, second


def case_fold_raw():
    first, second = fold_pair()
    return {
        "subtract_s": (first - second).total_seconds(),
        "eq": first == second,
        "offset0_s": int(first.utcoffset().total_seconds()),
        "offset1_s": int(second.utcoffset().total_seconds()),
        "utc0": first.astimezone(UTC).isoformat(),
        "utc1": second.astimezone(UTC).isoformat(),
    }


def case_fold_tzguard():
    first, second = fold_pair()
    report = tzguard.diagnose(first, second)
    return {"verdict": report["verdict"], "delta_seconds": report["delta_seconds"],
            "message": report["message"], "compare": tzguard.compare(first, second),
            "utc0": tzguard.to_utc(first).isoformat(),
            "utc1": tzguard.to_utc(second).isoformat()}


def case_date_object():
    out = {}
    day = date(2026, 12, 30)
    for name, call in (("is_aware", lambda: tzguard.is_aware(day)),
                       ("awareness", lambda: tzguard.awareness(day)),
                       ("to_utc", lambda: tzguard.to_utc(day, UTC))):
        try:
            call()
            out[name] = "no error"
        except Exception as exc:                      # noqa: BLE001 - recorded
            out[name] = f"{type(exc).__name__}: {exc}"
    return out


def case_none_tzinfo():
    value = datetime(2026, 12, 30, 12, 0, tzinfo=NoneOffset())
    aware = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    try:
        tzguard.require_aware(value)
        required = "no error"
    except ValueError as exc:
        required = f"ValueError: {exc}"
    return {"is_aware": tzguard.is_aware(value), "awareness": tzguard.awareness(value),
            "diagnose_mixed": tzguard.diagnose(value, aware)["verdict"],
            "to_utc_with_utc": tzguard.to_utc(value, UTC).isoformat(),
            "require_aware": required}


def case_parse_fraction():
    value = tzguard.parse_utc("2026-12-30T12:00:00.123456789Z")
    return {"half": tzguard.parse_utc("2026-12-30T12:00:00.5Z").isoformat(),
            "long": value.isoformat(), "microsecond": value.microsecond}


def case_parse_offsets():
    return {"offset_seconds": tzguard.parse_utc("2026-12-30T12:00:00+09:00:30").isoformat(),
            "negative_zero": tzguard.parse_utc("2026-12-30T12:00:00-00:00").isoformat(),
            "compact": tzguard.parse_utc("2026-12-30T12:00:00+0900").isoformat()}


def case_parse_rejects():
    out = {}
    for name, text in (("lowercase_z", "2026-12-30T12:00:00z"),
                       ("bare_date", "2026-12-30"),
                       ("naive", "2026-12-30T12:00:00")):
        try:
            tzguard.parse_utc(text)
            out[name] = "no error"
        except ValueError as exc:
            out[name] = f"ValueError: {exc}"
    return out


def case_assume_string():
    try:
        tzguard.to_utc(datetime(2026, 12, 30, 12, 0), "UTC")
        return {"error": "no error"}
    except TypeError as exc:
        return {"error": f"TypeError: {exc}"}


def case_zoneinfo_fold_assume():
    naive = datetime(2026, 11, 1, 1, 30)
    return {"fold0": tzguard.to_utc(naive, NY).isoformat(),
            "fold1": tzguard.to_utc(naive.replace(fold=1), NY).isoformat()}


def case_describe_naive():
    row = tzguard.describe(datetime(2026, 12, 30, 12, 0))
    return {"tzinfo": row["tzinfo"], "offset_seconds": row["offset_seconds"],
            "keys": sorted(row)}


CASES = {
    "fold_raw": case_fold_raw,
    "fold_tzguard": case_fold_tzguard,
    "date_object": case_date_object,
    "none_tzinfo": case_none_tzinfo,
    "parse_fraction": case_parse_fraction,
    "parse_offsets": case_parse_offsets,
    "parse_rejects": case_parse_rejects,
    "assume_string": case_assume_string,
    "zoneinfo_fold_assume": case_zoneinfo_fold_assume,
    "describe_naive": case_describe_naive,
}


def main() -> None:
    name = sys.argv[1]
    print(json.dumps(CASES[name](), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
