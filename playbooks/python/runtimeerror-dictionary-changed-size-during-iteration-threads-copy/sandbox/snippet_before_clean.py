"""Before with no stale session: the same loop runs to the end."""
from __future__ import annotations

import datetime

NOW = datetime.datetime(2026, 12, 30, 12, 0, tzinfo=datetime.timezone.utc)
TTL = datetime.timedelta(minutes=30)
sessions = {
    "a1": NOW - datetime.timedelta(minutes=5),
    "b2": NOW - datetime.timedelta(minutes=10),
    "c3": NOW - datetime.timedelta(minutes=2),
    "d4": NOW - datetime.timedelta(minutes=15),
}

for session, seen in sessions.items():
    if NOW - seen > TTL:
        del sessions[session]

print("sessions left:", sorted(sessions))
