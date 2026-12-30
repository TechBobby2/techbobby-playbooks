"""Parse the same ISO-8601 UTC string three ways and report what tzinfo each returns."""
from __future__ import annotations

import json
from datetime import datetime

TEXT = "2026-12-30T12:00:00Z"


def main() -> None:
    literal_z = datetime.strptime(TEXT, "%Y-%m-%dT%H:%M:%SZ")
    percent_z = datetime.strptime(TEXT, "%Y-%m-%dT%H:%M:%S%z")
    iso = datetime.fromisoformat(TEXT)
    offset_text = datetime.strptime("2026-12-30T12:00:00+09:00", "%Y-%m-%dT%H:%M:%S%z")
    print(json.dumps({
        "text": TEXT,
        "literal_z": literal_z.isoformat(),
        "literal_z_tzinfo": str(literal_z.tzinfo),
        "percent_z": percent_z.isoformat(),
        "percent_z_tzinfo": str(percent_z.tzinfo),
        "fromisoformat": iso.isoformat(),
        "fromisoformat_tzinfo": str(iso.tzinfo),
        "offset_input": offset_text.isoformat(),
        "offset_tzinfo": str(offset_text.tzinfo),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
