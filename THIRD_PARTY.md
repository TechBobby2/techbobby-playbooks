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

Quotations in README files and recorded JSON files come from these upstream sources and remain
subject to the same terms.

## `vendor/`

`playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/vendor/pkg/redislite/bin/redis-server`
is the Redis server 6.2.14 binary unpacked from the redislite 6.2.912183 wheel. It was not built
from this repository. It is excluded from the MIT license and is redistributed under the upstream
licenses of the wheel (redislite, BSD) and Redis 6.2.14 (BSD-3-Clause). It is used by that
playbook's probes and live tests; without it, those eight live tests are skipped.

## `certs/`

`playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/certs/` contains test-only
certificates and private keys generated locally for loopback tests. They are public test material,
not third-party files and not secrets; see that directory's `README.md` for details.
