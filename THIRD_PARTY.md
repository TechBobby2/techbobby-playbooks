# Third-party material

The repository's own code, probes, tests and prose are licensed under the MIT License in
[LICENSE](LICENSE). The directories and files listed below contain third-party material kept for
quotation checks and local reproduction. They are not covered by that MIT license and remain under
their upstream licenses. Where a file carries its own copyright or license notice, that notice
governs.

## `sources/`

Each playbook's `sources/` directory stores the documentation pages or source files whose lines a
playbook or probe quotes, and, where present, the script that fetches them. The upstream projects
represented there are:

- PostgreSQL documentation and source files (`playbooks/data/postgresql-*/sources/`): PostgreSQL
  License.
- nginx source and documentation (`playbooks/http/nginx-499-vs-408-*/sources/`): BSD-2-Clause.
- IETF RFCs (`rfc6455.txt`, `rfc5246.txt`, `rfc8446.txt`, and the RFCs fetched by the nginx
  fetch script): IETF Trust copyright and RFC license terms.
- Python documentation and PEPs: PSF License (PSF-2.0); the PEPs carry their own notices. The
  CPython 3.12.16 asyncio and `_asynciomodule.c` copies under
  `playbooks/python/task-exception-was-never-retrieved-who-retrieves-the-asyncio-failure/sources/cpython/`
  are PSF License material too.
- GNU Bash and GNU coreutils manuals, and Linux man-pages (`signal.7`, `core.5`): the licenses
  stated by their upstream projects (GPL and GFDL for the GNU manuals; the man-pages license for
  the manual pages).
- Kubernetes documentation: CC BY 4.0.
- Gunicorn source and documentation: Gunicorn's MIT license; Uvicorn source and documentation:
  Uvicorn's BSD-3-Clause license; `uvicorn_worker/_workers.py`: the license of the
  `uvicorn-worker` project.
- Redis configuration reference and eviction documentation: Redis 6.2 source is BSD-3-Clause; the
  documentation pages remain under the terms published on redis.io.
- OpenSSL documentation: Apache-2.0; the nginx SSL documentation page: BSD-2-Clause.
- curl documentation, manual and source files (`playbooks/http/curl-exit-code-7-52-56-35-which-layer-ended-the-request/sources/`):
  the curl license; OpenSSL 3.5.10 source files in the same directory: Apache-2.0.
- Linux man-pages 6.20 (`pthread_create(3)`, `fork(2)`, `setrlimit(2)`, `proc_pid_limits(5)`,
  `malloc(3)`, `mallopt(3)`) and kernel documentation (`sysctl/kernel.rst`, `sysctl/vm.rst`)
  under `playbooks/linux/pthread-create-failed-rlimit-nproc-rlimit-as-or-threads-max/sources/`:
  the man-pages project's license and the Linux kernel documentation license (GPL-2.0).
- glibc 2.41 source extracts (`malloc.c`, `arena.c`): LGPL-2.1-or-later (the upstream glibc
  2.41 release tarball); Linux 6.12 kernel source extracts (`kernel/fork.c`, `kernel/ucount.c`)
  in the same directory: GPL-2.0.
- Content-Encoding HTTP sources
  (`playbooks/http/contentdecodingerror-when-the-gzip-header-and-the-body-disagree/sources/`):
  the RFC 9110 text (IETF Trust); MDN Content-Encoding and Accept-Encoding pages (CC BY-SA
  2.5); the Python zlib documentation (PSF-2.0); the nginx gzip module page (BSD-2-Clause);
  the curl manual (curl license); urllib3 and requests documentation (MIT and Apache-2.0);
  and verbatim copies of installed client source lines from requests 2.34.2 (Apache-2.0),
  urllib3 2.8.0 (MIT), httpx 0.28.1 (BSD-3-Clause), aiohttp 3.14.5 (Apache-2.0) and CPython
  3.12.16 (PSF-2.0).
- CLOSE_WAIT socket sources
  (`playbooks/linux/too-many-close-wait-sockets-the-side-that-never-called-close/sources/`):
  the RFC 9293 text (IETF Trust); the Python socket, asyncio and http.server documentation
  pages (PSF-2.0); the tcp(7) manual page (Linux man-pages project license); the Linux kernel
  `ip-sysctl` documentation (GPL-2.0); and verbatim copies of installed CPython 3.12.16 stdlib
  files `http/server.py`, `socketserver.py` and `asyncio/selector_events.py` (PSF-2.0).
- ModuleNotFoundError script root sources
  (`playbooks/python/modulenotfounderror-script-folder-is-not-the-project-root/sources/`):
  the Python documentation pages for the command line, the module search path, sys.path,
  site.py, py_compile.py, runpy.py, the import system and venv (PSF-2.0); the PEP 552 text
  (its own notice); and verbatim copies of installed CPython 3.12.16 stdlib files `site.py`,
  `runpy.py`, `py_compile.py`, `importlib/_bootstrap.py` and `importlib/_bootstrap_external.py`
  (PSF-2.0).
- ImportError cannot import name sources
  (`playbooks/python/importerror-cannot-import-name-partial-module-cycle-or-shadow/sources/`):
  the Python 3.12 documentation pages for the import system, the import statement, the
  exceptions, typing, sys, importlib, builtins, functions, the modules FAQ and the tutorial
  modules section, plus the PEP 562 text (PSF-2.0; the PEP carries its own notice); and
  verbatim copies of installed CPython 3.12.16 source files `Python/ceval.c`,
  `Python/import.c`, `Objects/moduleobject.c`, `Lib/importlib/_bootstrap.py` and
  `Lib/typing.py` (PSF-2.0).
- ENOENT errno 2 sources
  (`playbooks/linux/enoent-errno-2-no-such-file-or-directory-which-name-is-missing/sources/`):
  the Python 3.12 documentation pages for exceptions, errno, os.path, os, functions, pathlib,
  shutil, subprocess and Using Python on Unix, plus the Python 3.13 exceptions page (PSF-2.0);
  and verbatim copies of CPython 3.12.16 source files `Objects/exceptions.c`,
  `Modules/_io/fileio.c`, `Python/fileutils.c`, `Lib/genericpath.py`, `Lib/posixpath.py`,
  `Lib/os.py`, `Modules/posixmodule.c` and `Lib/subprocess.py` (PSF-2.0), CPython 3.13
  `Objects/exceptions.c` (PSF-2.0) and Linux v6.12 `fs/binfmt_script.c`, `fs/binfmt_elf.c` and
  `fs/exec.c` (GPL-2.0).
- offset-naive and offset-aware datetime sources
  (`playbooks/python/cant-compare-offset-naive-and-offset-aware-datetimes-utcnow/sources/`):
  the Python documentation pages for datetime, sqlite3, time, zoneinfo, warnings and
  exceptions, plus the What's New in Python 3.12 page (PSF-2.0); and verbatim copies of
  CPython 3.12.16 source files `Modules/_datetimemodule.c`, `Modules/_sqlite/connection.c`,
  `Lib/_pydatetime.py`, `Lib/_strptime.py` and `Lib/sqlite3/dbapi2.py` (PSF-2.0).
- dictionary changed size during iteration sources
  (`playbooks/python/runtimeerror-dictionary-changed-size-during-iteration-threads-copy/sources/`):
  the Python 3.12 documentation pages for built-in types (dict views, dict, set), built-in
  exceptions, sys, threading, json and collections, the tutorial chapter on data structures
  and the language reference on compound statements (PSF-2.0); and verbatim copies of
  CPython 3.12.16 source files `Objects/dictobject.c`, `Objects/setobject.c`,
  `Objects/listobject.c`, `Objects/odictobject.c`, `Modules/_collectionsmodule.c`,
  `Modules/_json.c`, `Lib/json/encoder.py` and `Lib/collections/__init__.py`, plus the
  Python 3.13 `Lib/json/encoder.py` branch (PSF-2.0).
- 431 header limit sources
  (`playbooks/http/431-request-header-fields-too-large-gunicorn-uvicorn-aiohttp/sources/`):
  the RFC 9110 and RFC 6585 texts (IETF Trust); the Gunicorn settings page (Gunicorn's MIT
  license); the Uvicorn settings page (BSD-3-Clause); the aiohttp web reference (Apache-2.0);
  the h11 API page (MIT); and verbatim copies of installed source lines from gunicorn 27.0.1
  (MIT), uvicorn 0.54.0 (BSD-3-Clause), aiohttp 3.14.5 (Apache-2.0), h11 0.16.0 (MIT) and
  CPython 3.12.16 stdlib `http/server.py` and `http/client.py` (PSF-2.0).
- JSONDecodeError sources
  (`playbooks/http/jsondecodeerror-expecting-value-line-1-column-1-char-0/sources/`):
  the Python 3.12 json documentation page (PSF-2.0); the RFC 8259 text (IETF Trust); the
  httpx API page (BSD-3-Clause); the requests API page (Apache-2.0); and verbatim copies of
  installed source lines from CPython 3.12.16 stdlib `json/decoder.py` and `json/__init__.py`
  (PSF-2.0), httpx 0.28.1 (BSD-3-Clause), requests 2.34.2 (Apache-2.0), FastAPI 0.162.7
  (MIT), Starlette 1.10.0 (BSD-3-Clause) and Flask 3.1.3 (BSD-3-Clause).
- SQLite readonly database sources
  (`playbooks/data/sqlite3-operationalerror-attempt-to-write-a-readonly-database/sources/`):
  the SQLite documentation pages for result codes, WAL, URI filenames, PRAGMA and how to
  corrupt a database (SQLite is in the public domain); CPython 3.12.16 sqlite3 documentation
  (PSF-2.0); and verbatim copies of SQLite 3.46.1 source lines (`sqlite_main.c`,
  `sqlite_os_unix.c`, `sqlite_util.c`, `sqlite_vdbe.c`, `sqlite_wal.c`, `sqlite_pager.c`,
  `sqlite.h.in`, public domain) and CPython 3.12.16 `Modules/_sqlite/util.c` and
  `connection.c` (PSF-2.0).
- sqlite3 UNIQUE constraint failed sources
  (`playbooks/python/sqlite3-integrityerror-unique-constraint-failed-conflict-clauses/sources/`):
  the SQLite documentation pages for ON CONFLICT, UPSERT, INSERT, result codes, foreign key
  support, CREATE TRIGGER and PRAGMA (SQLite is in the public domain); CPython 3.12.16
  sqlite3 documentation (PSF-2.0); and verbatim copies of CPython 3.12.16
  `Modules/_sqlite/util.c`, `cursor.c` and `connection.c` (PSF-2.0).
- ssl.SSLWantReadError sources
  (`playbooks/python/ssl-sslwantreaderror-the-operation-did-not-complete-wait-on-what/sources/`):
  the Python 3.12 documentation pages for ssl, socket, select and selectors (PSF-2.0) and the
  OpenSSL 3.5 `SSL_get_error(3)` manual page (OpenSSL / Apache-2.0); and verbatim copies of
  CPython 3.12.16 source lines (`Modules/_ssl.c`, `Lib/ssl.py`, `Lib/selectors.py`; PSF-2.0).
- RuntimeError no current event loop sources
  (`playbooks/python/runtimeerror-no-current-event-loop-in-thread-mainthread/sources/`):
  the Python 3.12 and 3.14 asyncio documentation pages and the Python 3.14 what's new page
  (PSF-2.0); and verbatim copies of CPython 3.12.16 and 3.14.10 source lines
  (`Lib/asyncio/events.py`, `runners.py`, `base_events.py`, `tasks.py`; PSF-2.0).
- RecursionError C limit sources
  (`playbooks/python/recursionerror-maximum-recursion-depth-exceeded-c-limit/sources/`):
  the Python 3.12 documentation pages for sys, exceptions, threading, faulthandler, resource,
  json and traceback and the 3.11, 3.12 and 3.14 What's New pages (PSF-2.0); verbatim copies of
  CPython 3.12.16, 3.13 and 3.14 source lines (`Include/cpython/pystate.h`,
  `Include/internal/pycore_ceval.h`, `Python/ceval.c`, `Python/pystate.c`, `Python/sysmodule.c`,
  `Objects/object.c`, `Modules/_json.c`, `Modules/_pickle.c`, `Modules/faulthandler.c`,
  `Python/traceback.c`, `Python/ceval.c` (3.14), `InternalDocs/stack_protection.md`,
  `Lib/threading.py`; PSF-2.0) and Linux 6.12 kernel source extracts (`arch/x86/kernel/process.c`,
  `fs/binfmt_elf.c`, `kernel/fork.c`; GPL-2.0).
- Executor shutdown sources
  (`playbooks/python/runtimeerror-cannot-schedule-new-futures-after-interpreter-shutdown/sources/`):
  the Python 3.12 documentation pages for concurrent.futures, asyncio-eventloop, asyncio-task,
  asyncio-runner, threading, atexit and sys (PSF-2.0); and verbatim copies of CPython 3.12.16
  source lines (`Lib/concurrent/futures/thread.py`, `process.py`, `_base.py`,
  `Lib/asyncio/base_events.py`, `runners.py`, `threads.py`, `Lib/threading.py`,
  `Modules/atexitmodule.c`, `Python/sysmodule.c`, `Python/pylifecycle.c`; PSF-2.0).

- 413 Request Entity Too Large sources
  (`playbooks/http/413-request-entity-too-large-nginx-content-length-chunks/sources/`):
  the RFC 9110 text (IETF Trust); the nginx `ngx_http_core_module` page (BSD-2-Clause); the
  aiohttp web reference (Apache-2.0); the Cloudflare support Error 413 page (Cloudflare's
  site terms); and verbatim copies of source lines from nginx 1.26.3 (BSD-2-Clause), aiohttp
  3.14.5 (Apache-2.0), Starlette 1.10.0 (BSD-3-Clause), FastAPI 0.162.7 (MIT), Gunicorn
  27.0.1 (MIT) and curl 8.14.1 (curl license).

- asyncpg connection sources
  (`playbooks/python/asyncpg-cannot-perform-operation-another-operation-is-in-progress/sources/`):
  the Python 3.12 asyncio-task documentation (PSF-2.0); the asyncpg 0.32 documentation pages
  (Apache-2.0); the PostgreSQL 16 protocol-flow page (PostgreSQL License); and verbatim copies
  of source lines from asyncpg 0.32.0 (Apache-2.0: `connection.py`, `pool.py`, `cursor.py`,
  `transaction.py`, `connresource.py`, `protocol.pyx`, `exceptions/`).

- PermissionError errno 1 EPERM sources
  (`playbooks/linux/permissionerror-errno-1-operation-not-permitted-eperm-not-eacces/sources/`):
  the Linux man-pages 6.20 pages `capabilities(7)`, `errno(3)`, `seccomp(2)`, `ptrace(2)`,
  `chown(2)`, `chmod(2)`, `kill(2)`, `sched_setscheduler(2)`, `prlimit(2)`, `xattr(7)`,
  `raw(7)`, `mknod(2)`, `chroot(2)`, `clock_settime(2)`, `sethostname(2)`, `unshare(2)`,
  `user_namespaces(7)`, `open(2)` under the man-pages project's license; the Docker Docs seccomp
  security profile page (Apache-2.0); and verbatim copies of 25 Linux 6.12 kernel source files
  (`security/commoncap.c`, `kernel/sys.c`, `kernel/module/main.c`, `kernel/bpf/syscall.c`,
  `kernel/printk/printk.c`, `fs/open.c`, `fs/namei.c`, `fs/inode.c`, `net/ipv4/af_inet.c` and
  others; GPL-2.0) and CPython 3.12.16 `Modules/resource.c` (PSF-2.0).

- SSL WRONG_VERSION_NUMBER sources
  (`playbooks/tls/ssl-wrong-version-number-https-to-plain-text-port/sources/`): the Python 3.12
  documentation pages (PSF-2.0); the OpenSSL 3.5 documentation pages (Apache-2.0); the nginx
  `ngx_http_ssl_module` documentation page (BSD-2-Clause); the RFC 8446 and RFC 5246 texts
  (IETF Trust); the libcurl error list and the curl manual page (curl license); and verbatim
  copies of source lines from OpenSSL 3.5.10 (`ssl/record/methods/tlsany_meth.c`,
  `ssl/record/tls_common.c`, `include/openssl/sslerr.h`, `include/internal/common.h`;
  Apache-2.0), CPython 3.12.16 (`Modules/_ssl.c`; PSF-2.0) and nginx 1.27.0
  (`src/http/ngx_http_ssl_module.c`, `ngx_http_request.c`, `ngx_http_special_response.c`;
  BSD-2-Clause).

- asyncio.CancelledError sources
  (`playbooks/python/asyncio-cancellederror-where-it-lands-and-the-except-that-hides-it/sources/`):
  the Python 3.12 documentation pages (PSF-2.0: asyncio Task, Exceptions, Runner and event
  loop pages, concurrent.futures page); and verbatim copies of source lines from CPython 3.12.16
  (`Lib/asyncio/tasks.py`, `timeouts.py`, `taskgroups.py`, `futures.py`, `exceptions.py`,
  `runners.py`, `Lib/concurrent/futures/_base.py`; PSF-2.0).

- MemoryError RAM or RLIMIT_DATA sources
  (`playbooks/linux/memoryerror-unable-to-allocate-ram-or-rlimit-data/sources/`): the Python 3.12
  documentation pages (`resource`, `exceptions`, `mmap`; PSF-2.0) and the Linux man-pages
  `getrlimit(2)` page (man-pages license); and verbatim copies of source lines from Linux 6.12
  (`mm/mmap.c`, `mm/vma.h`, `mm/util.c`, `Documentation/mm/overcommit-accounting.rst`; GPL-2.0),
  CPython 3.12.16 (`Python/errors.c`, `Objects/exceptions.c`; PSF-2.0) and numpy 2.5.4
  (`numpy/_core/_exceptions.py`, `numpy/_core/src/multiarray/ctors.c`, `alloc.c`; BSD-3-Clause).

- ERR_TOO_MANY_REDIRECTS hop limit sources
  (`playbooks/http/err-too-many-redirects-10-20-30-50-hops-which-client-stops/sources/`): the RFC
  9110, RFC 9111 and RFC 6265 texts (IETF Trust); the Fetch Standard page (WHATWG); the Python
  3.12 `urllib.request` documentation page (PSF-2.0); the requests 2.34 API, httpx 0.28 API and
  aiohttp 3.14 client reference pages (Apache-2.0, BSD-3-Clause and Apache-2.0); the curl 8.14
  manual page and libcurl error list (curl license); and verbatim copies of source lines from
  CPython 3.12.16 (`Lib/urllib/request.py`; PSF-2.0), requests 2.34.2 (`requests/models.py`,
  `sessions.py`, `exceptions.py`; Apache-2.0), httpx 0.28.1 (`httpx/_config.py`, `_client.py`,
  `_exceptions.py`; BSD-3-Clause), aiohttp 3.14.5 (`aiohttp/client.py`, `client_exceptions.py`;
  Apache-2.0) and Chromium 159 (`net/url_request/url_request.h`, `url_request.cc`,
  `url_request_job.cc`, `content/browser/loader/navigation_url_loader_impl.h`, `.cc`;
  BSD-3-Clause).

- 407 Proxy Authentication Required sources
  (`playbooks/http/407-proxy-authentication-required-connect-credentials-no-proxy/sources/`):
  the RFC 9110 and RFC 9112 texts (IETF Trust); the Python 3.12 `urllib.request`
  documentation page (PSF-2.0); the httpx environment variables, requests advanced usage
  and aiohttp client advanced pages (BSD-3-Clause, Apache-2.0 and Apache-2.0); the curl 8.14
  manual page (curl license); and verbatim copies of source lines from CPython 3.12.16
  (`Lib/urllib/request.py`, `Lib/http/client.py`; PSF-2.0).

- sqlite3.ProgrammingError thread guard sources
  (`playbooks/python/sqlite3-programmingerror-sqlite-objects-created-in-a-thread/sources/`):
  the Python 3.12 `sqlite3` and `threading` documentation pages (PSF-2.0); the SQLite
  `threadsafe.html` page (SQLite is in the public domain); the FastAPI SQL databases
  tutorial page (MIT); the SQLAlchemy SQLite dialect page (MIT); and verbatim copies of
  CPython 3.12.16 source lines (`Modules/_sqlite/connection.c`, `cursor.c`, `module.c` and
  `__init__.py`; PSF-2.0).

Quotations in README files and recorded JSON files come from these upstream sources and remain
subject to the same terms.

## `vendor/`

`playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/vendor/pkg/redislite/bin/redis-server`
is the Redis server 6.2.14 binary (6,744,216 bytes, `redis-server --version` reports
`Redis server v=6.2.14`) unpacked from `redislite/bin/redis-server` in the redislite 6.2.912183
wheel for Python 3.12, published on PyPI:

- Wheel: `redislite-6.2.912183-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`
- URL: https://files.pythonhosted.org/packages/0b/b9/95ce807b397428704bfc01769848d0caa8417e7d3753785ccc14c3b05097/redislite-6.2.912183-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
- Wheel SHA-256 (matches the entry in https://pypi.org/pypi/redislite/6.2.912183/json): `6610f867c2c1b2022613c093d56cfe8293bdf6e081d2259d62b5f5318487c30e`
- `redislite/bin/redis-server` SHA-256: `e812d172f2b85b3f1303608a77fe9fc9b37727f6233cc94d7c9b996f17012be3`

The file committed here is byte-identical to `redislite/bin/redis-server` in that wheel (same
SHA-256). It was not built from this repository. It is excluded from the MIT license and is
redistributed under the upstream licenses of the wheel (redislite, BSD) and Redis 6.2.14
(BSD-3-Clause). It is used by that playbook's probes and live tests; without it, those eight live
tests are skipped.

## `certs/`

Two directories hold test-only certificates and private keys generated locally for the loopback
tests, and never used in production:

- `playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/certs/` (generated by
  `certs/generate.sh` with `openssl`)
- `playbooks/http/curl-exit-code-7-52-56-35-which-layer-ended-the-request/probes/certs/`
  (generated by `probes/curlcase.py`'s `ensure_cert()` with `openssl`)

They are public test material, not third-party files and not secrets; see each directory's
`README.md` for details.
