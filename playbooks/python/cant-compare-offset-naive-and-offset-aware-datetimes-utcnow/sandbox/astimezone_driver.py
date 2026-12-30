"""Compare astimezone(UTC) with replace(tzinfo=UTC) on one naive wall clock under a TZ value."""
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
    naive = datetime(2026, 12, 30, 12, 0, 0)
    via_astimezone = naive.astimezone(timezone.utc)
    via_replace = naive.replace(tzinfo=timezone.utc)
    print(json.dumps({
        "tz": tz,
        "astimezone": via_astimezone.isoformat(),
        "replace": via_replace.isoformat(),
        "diff_s": int((via_astimezone - via_replace).total_seconds()),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
