#!/usr/bin/env python3
"""Run curl for one URL and print what the exit code names, from curlguard's table."""
from __future__ import annotations

import subprocess
import sys

from curlguard import classify, parse_attempts


def explain(url: str) -> int:
    done = subprocess.run(
        ["curl", "-sS", "--connect-timeout", "5", "--max-time", "30",
         "--retry", "2", "--retry-all-errors", "-o", "/dev/null", url],
        capture_output=True, text=True)
    for attempt in parse_attempts(done.stderr):
        print(f"attempt failed: ({attempt.code}) {attempt.message}")
    entry = classify(done.returncode)
    print(f"exit {done.returncode} layer={entry.layer} retried_by={entry.retried_by}")
    print(entry.next_step)
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(explain(sys.argv[1]))
