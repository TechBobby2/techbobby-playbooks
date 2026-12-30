from datetime import datetime, timezone

naive = datetime(2026, 12, 30, 12, 0, 0)
aware = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)

print("== ->", naive == aware)
print("in ->", naive in [aware])
try:
    print(naive < aware)
except TypeError as exc:
    print("< ->", type(exc).__name__, exc)
try:
    print({aware: "aware"}[naive])
except KeyError as exc:
    print("dict -> KeyError", exc)
