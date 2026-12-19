"""The quotations: PostgreSQL 16.2 documentation pages, source lines and errcodes.txt.

Files are read from sources/ when present and downloaded from postgresql.org or the REL_16_2
tag otherwise. Every quote is located by exact substring search; a source quote's line number
is computed from that match, not typed. Documentation quotes are checked against the
whitespace-collapsed text of the saved HTML page.
"""
from __future__ import annotations

import html
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
sys.path.insert(0, str(HERE))

import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "04_sources.json"
TAG = "REL_16_2"
DOC_BASE = "https://www.postgresql.org/docs/16/"
RAW = f"https://raw.githubusercontent.com/postgres/postgres/{TAG}/"

DOCS = {
    "explicit-locking.html": DOC_BASE + "explicit-locking.html",
    "runtime-config-logging-19.html": "https://www.postgresql.org/docs/19/runtime-config-logging.html",
    "runtime-config-locks.html": DOC_BASE + "runtime-config-locks.html",
    "runtime-config-client.html": DOC_BASE + "runtime-config-client.html",
    "runtime-config-logging.html": DOC_BASE + "runtime-config-logging.html",
    "sql-select.html": DOC_BASE + "sql-select.html",
    "view-pg-locks.html": DOC_BASE + "view-pg-locks.html",
}
SRCS = {
    "proc.c": RAW + "src/backend/storage/lmgr/proc.c",
    "errcodes.txt": RAW + "src/backend/utils/errcodes.txt",
}

QUOTES = [
    ("deadlocks_intro", "doc", "explicit-locking.html",
     "PostgreSQL automatically detects deadlock situations and resolves them by aborting one "
     "of the transactions involved, allowing the other(s) to complete."),
    ("deadlocks_predict", "doc", "explicit-locking.html",
     "(Exactly which transaction will be aborted is difficult to predict and should not be "
     "relied upon.)"),
    ("deadlocks_row", "doc", "explicit-locking.html",
     "Note that deadlocks can also occur as the result of row-level locks (and thus, they can "
     "occur even if explicit locking is not used)."),
    ("deadlocks_order", "doc", "explicit-locking.html",
     "The best defense against deadlocks is generally to avoid them by being certain that all "
     "applications using a database acquire locks on multiple objects in a consistent order."),
    ("deadlocks_retry", "doc", "explicit-locking.html",
     "If it is not feasible to verify this in advance, then deadlocks can be handled "
     "on-the-fly by retrying transactions that abort due to deadlocks."),
    ("deadlocks_wait", "doc", "explicit-locking.html",
     "So long as no deadlock situation is detected, a transaction seeking either a "
     "table-level or row-level lock will wait indefinitely for conflicting locks to be "
     "released."),
    ("advisory_tx", "doc", "explicit-locking.html",
     "Transaction-level lock requests, on the other hand, behave more like regular lock "
     "requests: they are automatically released at the end of the transaction, and there is "
     "no explicit unlock operation."),
    ("sp_lock_release", "doc", "explicit-locking.html",
     "Once acquired, a lock is normally held until the end of the transaction. But if a lock "
     "is acquired after establishing a savepoint, the lock is released immediately if the "
     "savepoint is rolled back to."),
    ("dt_what", "doc", "runtime-config-locks.html",
     "This is the amount of time to wait on a lock before checking to see if there is a "
     "deadlock condition."),
    ("dt_cost", "doc", "runtime-config-locks.html",
     "The check for deadlock is relatively expensive, so the server doesn't run it every time "
     "it waits for a lock."),
    ("dt_exceed", "doc", "runtime-config-locks.html",
     "Ideally the setting should exceed your typical transaction time, so as to improve the "
     "odds that a lock will be released before the waiter decides to check for deadlock."),
    ("dt_log", "doc", "runtime-config-locks.html",
     "When log_lock_waits is set, this parameter also determines the amount of time to wait "
     "before a log message is issued about the lock wait."),
    ("dt_super", "doc", "runtime-config-locks.html",
     "Only superusers and users with the appropriate SET privilege can change this setting."),
    ("lt_abort", "doc", "runtime-config-client.html",
     "Abort any statement that waits longer than the specified amount of time while attempting "
     "to acquire a lock on a table, index, row, or other database object."),
    ("lt_each", "doc", "runtime-config-client.html",
     "The time limit applies separately to each lock acquisition attempt."),
    ("lt_zero", "doc", "runtime-config-client.html",
     "A value of zero (the default) disables the timeout."),
    ("llw_what", "doc", "runtime-config-logging.html",
     "Controls whether a log message is produced when a session waits longer than "
     "deadlock_timeout to acquire a lock."),
    ("llw_default_19", "doc", "runtime-config-logging-19.html",
     "This is useful in determining if lock waits are causing poor performance. The default "
     "is on."),
    ("nowait_what", "doc", "sql-select.html",
     "To prevent the operation from waiting for other transactions to commit, use either the "
     "NOWAIT or SKIP LOCKED option."),
    ("skip_what", "doc", "sql-select.html",
     "Skipping locked rows provides an inconsistent view of the data, so this is not suitable "
     "for general purpose work, but can be used to avoid lock contention with multiple "
     "consumers accessing a queue-like table."),
    ("pglocks_what", "doc", "view-pg-locks.html",
     "The view pg_locks provides access to information about the locks held by active "
     "processes within the database server."),
    ("checkdeadlock_comment", "src", "proc.c",
     "We only get to this routine, if DEADLOCK_TIMEOUT fired while waiting for a\n"
     " * lock to be released by some other process."),
    ("set_timer", "src", "proc.c",
     "Set timer so we can wake up after awhile and check for a deadlock."),
    ("delay_check", "src", "proc.c",
     "By delaying the check until we've waited for a bit, we can avoid\n"
     "\t * running the rather expensive deadlock-check code in most cases."),
    ("flexibility", "src", "proc.c",
     "preserve the flexibility to kill some other transaction than the\n"
     "\t\t * one detecting the deadlock"),
    ("errcode_40p01", "src", "errcodes.txt",
     "40P01    E    ERRCODE_T_R_DEADLOCK_DETECTED"
     "                                  deadlock_detected"),
    ("errcode_40001", "src", "errcodes.txt",
     "40001    E    ERRCODE_T_R_SERIALIZATION_FAILURE"
     "                              serialization_failure"),
    ("errcode_55p03", "src", "errcodes.txt",
     "55P03    E    ERRCODE_LOCK_NOT_AVAILABLE"
     "                                     lock_not_available"),
    ("errcode_25p02", "src", "errcodes.txt",
     "25P02    E    ERRCODE_IN_FAILED_SQL_TRANSACTION"
     "                              in_failed_sql_transaction"),
    ("errcode_57014", "src", "errcodes.txt",
     "57014    E    ERRCODE_QUERY_CANCELED"
     "                                         query_canceled"),
]


def fetch(path: Path, url: str) -> str:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            path.write_bytes(response.read())
    return path.read_text(encoding="utf-8", errors="replace")


def collapsed(raw: str) -> tuple[str, list[int]]:
    """Whitespace-collapsed page text, and for each character its index in ``raw``."""
    keep = []
    positions: list[int] = []
    skip = 0
    lower = raw.lower()
    i = 0
    while i < len(raw):
        if skip:
            skip -= 1
            i += 1
            continue
        if raw.startswith("<!--", i):
            end = raw.find("-->", i)
            i = len(raw) if end < 0 else end + 3
            continue
        for tag in ("<script", "<style"):
            if lower.startswith(tag, i):
                end = raw.find("</" + tag[1:], i)
                i = len(raw) if end < 0 else raw.find(">", end) + 1
        if i < len(raw) and raw[i] == "<":
            end = raw.find(">", i)
            i = len(raw) if end < 0 else end + 1
            keep.append(" ")
            positions.append(i - 1)
            continue
        if raw[i].isspace():
            if not keep or keep[-1] != " ":
                keep.append(" ")
                positions.append(i)
            i += 1
            continue
        keep.append(raw[i])
        positions.append(i)
        i += 1
    text = html.unescape("".join(keep))
    text = " ".join(text.split())
    # A tag between a word and its full stop (The default is <literal>on</literal>.) leaves a
    # space that the page does not show; collapse it so a quotation reads as the page does.
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return text, positions


def main() -> None:
    records = []
    for key, kind, name, quote in QUOTES:
        if kind == "doc":
            raw = fetch(SOURCES / name, DOCS[name])
            text, _ = collapsed(raw)
            found = quote in text
            records.append({"key": key, "kind": "doc", "file": name, "url": DOCS[name],
                            "quote": quote, "found": found,
                            "chars": len(quote)})
        else:
            raw = fetch(SOURCES / name, SRCS[name])
            found = quote in raw
            line = raw[:raw.index(quote)].count("\n") + 1 if found else None
            records.append({"key": key, "kind": "src", "file": name, "url": SRCS[name],
                            "quote": quote, "found": found, "line": line,
                            "chars": len(quote)})
        if not records[-1]["found"]:
            print("MISSING", key, name, repr(quote[:60]))
    missing = [r["key"] for r in records if not r["found"]]
    report = {"tag": TAG, "server_version_tested": "16.2", "quotes": records,
              "verified": len(records) - len(missing), "total": len(records),
              "missing": missing}
    pgprobe.write_result("04_sources.json", report)
    for record in records:
        print(f"{'ok ' if record['found'] else 'NO '} {record['key']:<22} {record['file']:<28}"
              f" {record.get('line', '')}")
    print(f"{report['verified']}/{report['total']} verified")
    if missing:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
