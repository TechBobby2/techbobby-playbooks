"""Drop stale sessions by deleting stale entries inside the loop."""
from __future__ import annotations

import datetime

NOW = datetime.datetime(2026, 12, 30, 12, 0, tzinfo=datetime.timezone.utc)
TTL = datetime.timedelta(minutes=30)
sessions = {
    "a1": NOW - datetime.timedelta(minutes=5),
    "b2": NOW - datetime.timedelta(minutes=45),
    "c3": NOW - datetime.timedelta(minutes=2),
    "d4": NOW - datetime.timedelta(hours=2),
}

for session in [name for name, seen in sessions.items() if NOW - seen > TTL]:
    del sessions[session]

print("sessions left:", sorted(sessions))
