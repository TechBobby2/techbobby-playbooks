"""Measure the utcnow().timestamp() error and the DST shift under one TZ value."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone


def main() -> None:
    tz = sys.argv[1]
    os.environ["TZ"] = tz
    time.tzset()
    now_ts = time.time()
    epoch = datetime.utcnow().timestamp()      # noqa: DTZ003 - the subject under test
    now_ts2 = time.time()
    error = epoch - (now_ts + now_ts2) / 2
    dates = {}
    for label, day in (("winter", (2026, 12, 30, 12, 0, 0)), ("summer", (2026, 7, 1, 12, 0, 0))):
        naive = datetime(*day)
        aware = datetime(*day, tzinfo=timezone.utc)
        dates[label] = round(naive.timestamp() - aware.timestamp())
    row = {
        "tz": tz,
        "error_s": round(error),
        "error_raw": round(error, 3),
        "tzname": list(time.tzname),
        "timezone": time.timezone,
        "altzone": time.altzone,
        "daylight": time.daylight,
        "winter_error_s": dates["winter"],
        "summer_error_s": dates["summer"],
    }
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
