"""Print repr(), str() and hash() facts of the naive and aware values used throughout the page.

The raw hash values are left out of the record: the naive hash is salted per process, so only
the comparisons (equal or not) repeat across fresh interpreters.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone


def main() -> None:
    naive = datetime(2026, 12, 30, 12, 0)
    aware = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    aware_kst = datetime(2026, 12, 30, 21, 0, tzinfo=timezone(timedelta(hours=9)))
    try:
        {aware: "aware"}[naive]
        miss, message = "returned", ""
    except Exception as exc:                      # noqa: BLE001 - recorded
        miss, message = type(exc).__name__, str(exc)
    row = {
        "naive_repr": repr(naive),
        "aware_repr": repr(aware),
        "naive_str": str(naive),
        "aware_str": str(aware),
        "naive_repr_has_tzinfo": "tzinfo" in repr(naive),
        "aware_repr_has_tzinfo": "tzinfo=" in repr(aware),
        "aware_repr_has_offset_text": "+00:00" in repr(aware),
        "aware_str_has_offset_text": "+00:00" in str(aware),
        "hash_equal": hash(naive) == hash(aware),
        "hash_aware_kst_equal": hash(aware) == hash(aware_kst),
        "dict_miss": miss,
        "dict_miss_message": message,
    }
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
