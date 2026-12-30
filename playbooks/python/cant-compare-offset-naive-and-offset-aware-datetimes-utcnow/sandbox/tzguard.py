"""Make naive and aware datetimes fail at the boundary instead of nine hours later.

    python3 tzguard.py --a 2026-12-30T12:00:00Z --b 2026-12-30T12:00:00+09:00
    python3 tzguard.py --a 2026-12-30T12:00:00 --b 2026-12-30T12:00:00Z --json

Exit codes: 0 both-aware (or --assume-hours applied, or a single aware value), 2 mixed,
3 naive (a single naive value or two naive values), 1 unreadable input or a usage error.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone, tzinfo

UTC = timezone.utc
EXIT_OK = 0
EXIT_MIXED = 2
EXIT_NAIVE = 3      # a naive value with no aware counterpart: one value, or two naive values
EXIT_INPUT = 1      # unreadable ISO text, --assume-hours out of range, or a usage error


def is_aware(value: datetime) -> bool:
    if not isinstance(value, datetime):
        raise TypeError(f"expected datetime, got {type(value).__name__}")
    return value.tzinfo is not None and value.tzinfo.utcoffset(value) is not None


def awareness(value: datetime) -> str:
    return "aware" if is_aware(value) else "naive"


def require_aware(value: datetime, name: str = "value") -> datetime:
    if not is_aware(value):
        raise ValueError(f"{name} is naive: attach a timezone before comparing or subtracting")
    return value


def to_utc(value: datetime, assume: tzinfo | None = None) -> datetime:
    if not is_aware(value):
        if assume is None:
            raise ValueError("naive datetime with no assume=: refusing to guess a timezone")
        if not isinstance(assume, tzinfo):
            raise TypeError(f"assume must be a tzinfo, got {type(assume).__name__}")
        return value.replace(tzinfo=assume).astimezone(UTC)
    if assume is not None and not isinstance(assume, tzinfo):
        raise TypeError(f"assume must be a tzinfo, got {type(assume).__name__}")
    return value.astimezone(UTC)


def timestamp_utc(value: datetime, assume: tzinfo | None = None) -> float:
    return to_utc(value, assume).timestamp()


def compare(left: datetime, right: datetime, assume: tzinfo | None = None) -> int:
    a = to_utc(left, assume)
    b = to_utc(right, assume)
    return (a > b) - (a < b)


def parse_utc(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    require_aware(value, "text")
    return value.astimezone(UTC)


def diagnose(left: datetime, right: datetime) -> dict:
    # Convert to UTC first: CPython compares wall clocks when two aware values share
    # the same tzinfo, so a DST fold pair would subtract to 0 s without this step.
    kinds = (awareness(left), awareness(right))
    if kinds == ("aware", "aware"):
        delta = (to_utc(left) - to_utc(right)).total_seconds()
        return {"verdict": "both-aware", "delta_seconds": delta,
                "message": f"a - b = {delta:g} s"}
    if kinds == ("naive", "naive"):
        delta = (left - right).total_seconds()
        return {"verdict": "both-naive", "delta_seconds": delta,
                "message": "the comparison runs on wall clock only"}
    return {"verdict": "mixed", "delta_seconds": None,
            "message": "< raises TypeError, == returns False, - raises TypeError"}


def describe(value: datetime) -> dict:
    if not is_aware(value):
        return {"awareness": "naive", "iso": value.isoformat(), "tzinfo": "None",
                "offset_seconds": None}
    offset = value.utcoffset()
    return {"awareness": "aware", "iso": value.isoformat(), "tzinfo": str(value.tzinfo),
            "offset_seconds": int(offset.total_seconds()) if offset is not None else None}


class _ArgumentParser(argparse.ArgumentParser):
    """argparse exits 2 on a usage error; 2 is the mixed verdict here, so usage exits 1."""

    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        self.exit(EXIT_INPUT, f"{self.prog}: error: {message}\n")


def main(argv: list[str] | None = None) -> int:
    parser = _ArgumentParser(prog="tzguard.py", description=__doc__)
    parser.add_argument("--a", required=True)
    parser.add_argument("--b")
    parser.add_argument("--assume-hours", type=float, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        left = datetime.fromisoformat(args.a)
        right = datetime.fromisoformat(args.b) if args.b else None
    except ValueError as exc:
        print(f"input: {exc}", file=sys.stderr)
        return EXIT_INPUT
    if args.assume_hours is not None and not -24 < args.assume_hours < 24:
        print("input: --assume-hours must be between -24 and 24 hours", file=sys.stderr)
        return EXIT_INPUT
    assume = timezone(timedelta(hours=args.assume_hours)) if args.assume_hours is not None else None
    if right is None:
        report = {"a": describe(left)}
        code = EXIT_OK if report["a"]["awareness"] == "aware" else EXIT_NAIVE
    elif assume is not None:
        delta = (to_utc(left, assume) - to_utc(right, assume)).total_seconds()
        report = {"verdict": "assumed", "delta_seconds": delta,
                  "assumed_offset_seconds": int(assume.utcoffset(None).total_seconds()),
                  "message": f"a - b = {delta:g} s after applying assume",
                  "a": describe(left), "b": describe(right)}
        code = EXIT_OK
    else:
        report = diagnose(left, right)
        report["a"] = describe(left)
        report["b"] = describe(right)
        code = {"both-aware": EXIT_OK, "mixed": EXIT_MIXED, "both-naive": EXIT_NAIVE}[
            report["verdict"]]
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    elif "verdict" in report:
        print(f"{report['verdict']}: {report['message']}")
    else:
        print(f"a: {report['a']['awareness']} {report['a']['iso']}")
    return code


if __name__ == "__main__":
    sys.exit(main())
