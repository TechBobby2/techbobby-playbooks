import os
import time
from datetime import datetime, timezone

for tz in ("UTC", "Asia/Seoul", "America/New_York"):
    os.environ["TZ"] = tz
    time.tzset()
    wrong = datetime.utcnow().timestamp()
    right = datetime.now(timezone.utc).timestamp()
    print(tz, "error seconds:", round(wrong - right))
