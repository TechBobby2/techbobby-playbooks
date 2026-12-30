"""Expiry check: utcnow() is naive; the parsed expiry carries +00:00."""
import datetime

EXPIRES_AT = datetime.datetime.fromisoformat("2099-12-31T23:59:59+00:00")


def is_expired():
    now = datetime.datetime.now(datetime.timezone.utc)
    return now >= EXPIRES_AT


if __name__ == "__main__":
    print("expired:", is_expired())
