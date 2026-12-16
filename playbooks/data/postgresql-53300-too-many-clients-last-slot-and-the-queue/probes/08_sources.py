"""The quotations: PostgreSQL 16.2 source lines, the 16.2 documentation, and asyncpg 0.32.0.

Source files are read from sources/ when present and downloaded from the REL_16_2 tag otherwise.
Every quote is located by exact substring search; the line number is computed from that match,
not typed. Documentation quotes are checked against the whitespace-collapsed text of the saved
HTML page.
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

OUT = pgprobe.RESULTS / "08_sources.json"
TAG = "REL_16_2"
BASE = f"https://raw.githubusercontent.com/postgres/postgres/{TAG}/"
DOCS = {
    "conn_doc": "https://www.postgresql.org/docs/16/runtime-config-connection.html",
    "client_doc": "https://www.postgresql.org/docs/16/runtime-config-client.html",
}

PG_FILES = {
    "errcodes": "src/backend/utils/errcodes.txt",
    "postmaster": "src/backend/postmaster/postmaster.c",
    "proc": "src/backend/storage/lmgr/proc.c",
    "postinit": "src/backend/utils/init/postinit.c",
    "guc_tables": "src/backend/utils/misc/guc_tables.c",
    "postgres": "src/backend/tcop/postgres.c",
}

PG_QUOTES = {
    "errcodes_53300": ("errcodes", "53300    E    ERRCODE_TOO_MANY_CONNECTIONS"
                       "                                   too_many_connections"),
    "errcodes_25p02": ("errcodes", "25P02    E    ERRCODE_IN_FAILED_SQL_TRANSACTION"
                       "                              in_failed_sql_transaction"),
    "errcodes_25p03": ("errcodes", "25P03    E    ERRCODE_IDLE_IN_TRANSACTION_SESSION_TIMEOUT"
                       "                    idle_in_transaction_session_timeout"),
    "errcodes_55p03": ("errcodes", "55P03    E    ERRCODE_LOCK_NOT_AVAILABLE"
                       "                                     lock_not_available"),
    "errcodes_57014": ("errcodes", "57014    E    ERRCODE_QUERY_CANCELED"
                       "                                         query_canceled"),
    "errcodes_57p01": ("errcodes", "57P01    E    ERRCODE_ADMIN_SHUTDOWN"
                       "                                         admin_shutdown"),
    "errcodes_57p05": ("errcodes", "57P05    E    ERRCODE_IDLE_SESSION_TIMEOUT"
                       "                                   idle_session_timeout"),
    "postmaster_toomany": ("postmaster",
                           '\t\tcase CAC_TOOMANY:\n'
                           '\t\t\tereport(FATAL,\n'
                           '\t\t\t\t\t(errcode(ERRCODE_TOO_MANY_CONNECTIONS),\n'
                           '\t\t\t\t\t errmsg("sorry, too many clients already")));\n'
                           '\t\t\tbreak;'),
    "proc_toomany": ("proc",
                     '\t\tereport(FATAL,\n'
                     '\t\t\t\t(errcode(ERRCODE_TOO_MANY_CONNECTIONS),\n'
                     '\t\t\t\t errmsg("sorry, too many clients already")));\n'
                     '\t}'),
    "postinit_reserved": ("postinit",
                          '\t/*\n'
                          '\t * The last few connection slots are reserved for superusers and roles\n'
                          '\t * with privileges of pg_use_reserved_connections.  Replication\n'
                          '\t * connections are drawn from slots reserved with max_wal_senders and are\n'
                          '\t * not limited by max_connections, superuser_reserved_connections, or\n'
                          '\t * reserved_connections.\n'
                          '\t *\n'
                          '\t * Note: At this point, the new backend has already claimed a proc struct,\n'
                          '\t * so we must check whether the number of free slots is strictly less than\n'
                          '\t * the reserved connection limits.\n'
                          '\t */\n'
                          '\tif (!am_superuser && !am_walsender &&\n'
                          '\t\t(SuperuserReservedConnections + ReservedConnections) > 0 &&\n'
                          '\t\t!HaveNFreeProcs(SuperuserReservedConnections + ReservedConnections, &nfree))\n'
                          '\t{\n'
                          '\t\tif (nfree < SuperuserReservedConnections)\n'
                          '\t\t\tereport(FATAL,\n'
                          '\t\t\t\t\t(errcode(ERRCODE_TOO_MANY_CONNECTIONS),\n'
                          '\t\t\t\t\t errmsg("remaining connection slots are reserved for roles with the %s attribute",\n'
                          '\t\t\t\t\t\t\t"SUPERUSER")));\n'
                          '\n'
                          '\t\tif (!has_privs_of_role(GetUserId(), ROLE_PG_USE_RESERVED_CONNECTIONS))\n'
                          '\t\t\tereport(FATAL,\n'
                          '\t\t\t\t\t(errcode(ERRCODE_TOO_MANY_CONNECTIONS),\n'
                          '\t\t\t\t\t errmsg("remaining connection slots are reserved for roles with privileges of the \\"%s\\" role",\n'
                          '\t\t\t\t\t\t\t"pg_use_reserved_connections")));\n'
                          '\t}'),
    "proc_have_n_free": ("proc",
                         'bool\n'
                         'HaveNFreeProcs(int n, int *nfree)\n'
                         '{\n'
                         '\tdlist_iter\titer;\n'
                         '\n'
                         '\tAssert(n > 0);\n'
                         '\tAssert(nfree);\n'
                         '\n'
                         '\tSpinLockAcquire(ProcStructLock);\n'
                         '\n'
                         '\t*nfree = 0;\n'
                         '\tdlist_foreach(iter, &ProcGlobal->freeProcs)\n'
                         '\t{\n'
                         '\t\t(*nfree)++;\n'
                         '\t\tif (*nfree == n)\n'
                         '\t\t\tbreak;\n'
                         '\t}\n'
                         '\n'
                         '\tSpinLockRelease(ProcStructLock);\n'
                         '\n'
                         '\treturn (*nfree == n);\n'
                         '}'),
    "guc_max_connections": ("guc_tables",
                            '\t\t{"max_connections", PGC_POSTMASTER, CONN_AUTH_SETTINGS,\n'
                            '\t\t\tgettext_noop("Sets the maximum number of concurrent connections."),\n'
                            '\t\t\tNULL\n'
                            '\t\t},\n'
                            '\t\t&MaxConnections,\n'
                            '\t\t100, 1, MAX_BACKENDS,'),
    "guc_superuser_reserved": ("guc_tables",
                               '\t\t{"superuser_reserved_connections", PGC_POSTMASTER, CONN_AUTH_SETTINGS,\n'
                               '\t\t\tgettext_noop("Sets the number of connection slots reserved for superusers."),\n'
                               '\t\t\tNULL\n'
                               '\t\t},\n'
                               '\t\t&SuperuserReservedConnections,\n'
                               '\t\t3, 0, MAX_BACKENDS,'),
    "guc_reserved_connections": ("guc_tables",
                                 '\t\t{"reserved_connections", PGC_POSTMASTER, CONN_AUTH_SETTINGS,\n'
                                 '\t\t\tgettext_noop("Sets the number of connection slots reserved for roles "\n'
                                 '\t\t\t\t\t\t "with privileges of pg_use_reserved_connections."),\n'
                                 '\t\t\tNULL\n'
                                 '\t\t},\n'
                                 '\t\t&ReservedConnections,\n'
                                 '\t\t0, 0, MAX_BACKENDS,'),
    "guc_idle_in_txn": ("guc_tables",
                        '\t\t{"idle_in_transaction_session_timeout", PGC_USERSET, CLIENT_CONN_STATEMENT,\n'
                        '\t\t\tgettext_noop("Sets the maximum allowed idle time between queries, when in a transaction."),\n'
                        '\t\t\tgettext_noop("A value of 0 turns off the timeout."),\n'
                        '\t\t\tGUC_UNIT_MS\n'
                        '\t\t},\n'
                        '\t\t&IdleInTransactionSessionTimeout,'),
    "guc_idle_session": ("guc_tables",
                         '\t\t{"idle_session_timeout", PGC_USERSET, CLIENT_CONN_STATEMENT,\n'
                         '\t\t\tgettext_noop("Sets the maximum allowed idle time between queries, when not in a transaction."),\n'
                         '\t\t\tgettext_noop("A value of 0 turns off the timeout."),\n'
                         '\t\t\tGUC_UNIT_MS\n'
                         '\t\t},\n'
                         '\t\t&IdleSessionTimeout,'),
    "postgres_57p01": ("postgres",
                       '\t\telse\n'
                       '\t\t\tereport(FATAL,\n'
                       '\t\t\t\t\t(errcode(ERRCODE_ADMIN_SHUTDOWN),\n'
                       '\t\t\t\t\t errmsg("terminating connection due to administrator command")));\n'
                       '\t}'),
    "postgres_57p05": ("postgres",
                       '\tif (IdleSessionTimeoutPending)\n'
                       '\t{\n'
                       '\t\t/* As above, ignore the signal if the GUC has been reset to zero. */\n'
                       '\t\tif (IdleSessionTimeout > 0)\n'
                       '\t\t\tereport(FATAL,\n'
                       '\t\t\t\t\t(errcode(ERRCODE_IDLE_SESSION_TIMEOUT),\n'
                       '\t\t\t\t\t errmsg("terminating connection due to idle-session timeout")));'),
}

ASYNC_FILES = {
    "asyncpg_exceptions": "exceptions/__init__.py",
    "asyncpg_pool": "pool.py",
    "asyncpg_compat": "_asyncio_compat.py",
}

ASYNC_QUOTES = {
    "asyncpg_53300": ("asyncpg_exceptions",
                      "class TooManyConnectionsError(InsufficientResourcesError):\n"
                      "    sqlstate = '53300'"),
    "asyncpg_acquire_timeout": ("asyncpg_pool",
                                "        if timeout is None:\n"
                                "            return await _acquire_impl()\n"
                                "        else:\n"
                                "            return await compat.wait_for(\n"
                                "                _acquire_impl(), timeout=timeout)"),
    "asyncpg_wait_for_doc": ("asyncpg_compat",
                             "    Returns result of the Future or coroutine.  When a timeout occurs,\n"
                             "    it cancels the task and raises TimeoutError."),
}

DOC_QUOTES = {
    "doc_max_connections": ("conn_doc",
                            "Determines the maximum number of concurrent connections to the database server."),
    "doc_superuser": ("conn_doc",
                      "At most max_connections connections can ever be active simultaneously."),
    "doc_superuser_default": ("conn_doc", "The default value is three connections."),
    "doc_reserved": ("conn_doc", "The default value is zero connections."),
    "doc_idle_session": ("client_doc",
                         "Terminate any session that has been idle (that is, waiting for a client query), "
                         "but not within an open transaction, for longer than the specified amount of time."),
    "doc_idle_in_txn": ("client_doc",
                        "Terminate any session that has been idle (that is, waiting for a client query) "
                        "within an open transaction for longer than the specified amount of time."),
    "doc_statement_timeout": ("client_doc",
                              "Abort any statement that takes more than the specified amount of time."),
    "doc_lock_timeout": ("client_doc",
                         "Abort any statement that waits longer than the specified amount of time while "
                         "attempting to acquire a lock on a table, index, row, or other database object."),
}


def fetch(url: str, path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        path.write_bytes(response.read())


def collapsed(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def main() -> None:
    import asyncpg

    quotes: dict = {}
    for key, relative in PG_FILES.items():
        fetch(BASE + relative, SOURCES / relative)
    for key, text in PG_QUOTES.items():
        source_key, needle = text
        path = SOURCES / PG_FILES[source_key]
        content = path.read_text(encoding="utf-8")
        count = content.count(needle)
        if count != 1:
            raise SystemExit(f"{key}: quote found {count} times in {PG_FILES[source_key]}")
        line = content[:content.index(needle)].count("\n") + 1
        lines = needle.count("\n") + 1
        quotes[key] = {"file": PG_FILES[source_key], "line": line, "lines": lines,
                       "quote": needle, "tag": TAG}

    async_root = Path(asyncpg.__file__).parent
    for key, relative in ASYNC_FILES.items():
        path = async_root / relative
        if not path.exists():
            raise SystemExit(f"{key}: {path} is missing")
    for key, text in ASYNC_QUOTES.items():
        source_key, needle = text
        path = async_root / ASYNC_FILES[source_key]
        content = path.read_text(encoding="utf-8")
        count = content.count(needle)
        if count != 1:
            raise SystemExit(f"{key}: quote found {count} times in {ASYNC_FILES[source_key]}")
        line = content[:content.index(needle)].count("\n") + 1
        quotes[key] = {"file": f"asyncpg/{ASYNC_FILES[source_key]}", "line": line,
                       "lines": needle.count("\n") + 1, "quote": needle,
                       "version": asyncpg.__version__}

    docs_text = {}
    for key, url in DOCS.items():
        name = url.rsplit("/", 1)[-1]
        fetch(url, SOURCES / name)
        raw = (SOURCES / name).read_text(encoding="utf-8")
        plain = collapsed(html.unescape(re.sub(r"<[^>]+>", " ", raw)))
        docs_text[key] = plain
    for key, (doc_key, needle) in DOC_QUOTES.items():
        if needle not in docs_text[doc_key]:
            raise SystemExit(f"{key}: the documentation sentence is not on the saved page")
        quotes[key] = {"file": DOCS[doc_key].rsplit("/", 1)[-1], "url": DOCS[doc_key],
                       "line": None, "lines": None, "quote": needle, "kind": "documentation"}

    payload = {"tag": TAG, "asyncpg": asyncpg.__version__, "quotes": quotes,
               "server_version_tested": "16.2"}
    pgprobe.write_result("08_sources.json", payload)
    for key, record in quotes.items():
        where = (f"{record['file']}:{record['line']}" if record["line"] else record["file"])
        print(f"{key:<28} {where:<46} {record['lines'] or '-':>3} lines")
    print(f"{len(quotes)} quotes verified")


if __name__ == "__main__":
    main()
