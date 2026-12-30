"""Two-pass patterns for changing a dict while visiting it."""
from __future__ import annotations

import datetime


def purge_stale(sessions: dict, now: datetime.datetime, ttl: datetime.timedelta) -> list[str]:
    """Collect the stale names on a read-only pass, then delete them in a second loop."""
    stale = [name for name, seen in sessions.items() if now - seen > ttl]
    for name in stale:
        del sessions[name]
    return stale


def merge_missing(target: dict, additions: dict) -> list[str]:
    """Add keys the target does not have yet; the loop walks the additions, not the target."""
    added = [key for key in additions if key not in target]
    for key in added:
        target[key] = additions[key]
    return added
