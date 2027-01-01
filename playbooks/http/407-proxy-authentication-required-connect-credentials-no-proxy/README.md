# 407 Proxy Authentication Required: CONNECT, credentials, NO_PROXY

Five clients (requests 2.34.2, httpx 0.28.1, urllib from CPython 3.12.16, aiohttp 3.14.5,
curl 8.14.1), plain `http://` and `https://` CONNECT, five fresh child processes each: 10
cases x 5 = 50 runs against a loopback proxy that answers 407 until it sees
`Proxy-Authorization`, and all 10 cells identical. Over plain HTTP four of the five clients
returned the 407 response without raising (`urllib` raised `HTTPError 407`); over HTTPS all
five ended inside the CONNECT tunnel as `ProxyError`, `ProxyError`, `URLError`,
`ClientHttpProxyError` or curl exit 56. 21 credential cases x 5 = 105 runs: a proxy URL
carrying `user:p%40ss@` decoded to `user:p@ss` in 10 of 10 cells with 1 request to the
proxy, and `ProxyBasicAuthHandler` took 2 requests. 18 environment cases x 5 clients x 5
runs = 450 runs (42 proxied, 48 direct, 90 of 90 identical): curl ignores upper-case
`HTTP_PROXY`, a `NO_PROXY` CIDR entry bypasses requests and curl but not httpx or urllib,
a port entry works in httpx and urllib only, and aiohttp reads nothing until
`trust_env=True` (40 more runs). Six layouts of 100 sequential requests x 5 = 3,000
requests: direct `http://` 0.396 ms per request, the same through the proxy 0.756 ms, and a
fresh HTTPS call 6.312 ms without a proxy against 6.737 ms through a new tunnel, so the
tunnel is 0.425 ms of the 5.845 ms a new connection adds over a reused direct session.
Changing line 28 of the 35-line Quick fix script to put `user:pass@` in the proxy URL takes
it from exit 1 to exit 0 in 5 of 5 runs. `sandbox/proxyguard.py` is the module (49 checks x
5 runs, 49 of 49 as expected), and 67 pytest checks hold the records and the module.

Article: <https://techbobby.com/407-proxy-authentication-required-connect-credentials-no-proxy/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    67 passed

CPython 3.12 with pytest 8.3.4, loopback only; nothing needs the network. The 67 checks
are 17 replay checks (`tests/test_records.py`) that compare the recorded JSON under
`results/` with the figures the probe runs recorded, and 50 module checks
(`tests/test_proxyguard.py`) that exercise `sandbox/proxyguard.py` against real exception
objects built from the installed requests, httpx and aiohttp packages. `probes/` holds the
harness that wrote every record; the probes are not run in CI. `probes/10_preexisting.py`
is not shipped here because it reads a snapshot of the blog's REST API listing kept
outside the repository; its record `results/10_preexisting.json` is shipped because a
test reads it. `probes/11_upstream.py` downloads the public documentation pages and
CPython sources to re-check the saved quotations, so it needs network access and is not
run in CI either.

## Expected output

    $ python3 sandbox/snippet_before.py
    HTTPError 407 Proxy Authentication Required
    $ echo $?
    1

    $ python3 sandbox/snippet_after.py
    200 origin-ok
    $ echo $?
    0

The Before script asks a 407 proxy through `urllib.request.ProxyHandler` with no
credentials in the proxy URL. The After script changes line 28 of the same 35-line file to
`http://user:pass@127.0.0.1:<port>` and sends `Proxy-Authorization: Basic` on the first
request. The same trap stays quiet elsewhere over plain HTTP: `sandbox/snippet_requests.py`
prints `status 407 proxy says no` and exits 0, `sandbox/snippet_curl.py` prints
`rc 0 body proxy says no` and exits 0, and `sandbox/snippet_handler.py` uses
`ProxyBasicAuthHandler` and prints `200 origin-ok requests 2`.

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_attempts.json`) | 5 clients x 2 schemes x 5 fresh child processes = 50 | 10 of 10 identical; plain HTTP returns status 407 and body `proxy says no` in requests, httpx, aiohttp and curl, `HTTPError 407` in urllib; HTTPS ends without a response in all 5 cells: requests `ProxyError` whose last cause is `OSError('Tunnel connection failed: 407 Proxy Authentication Required')`, httpx `ProxyError: 407 Proxy Authentication Required`, urllib `URLError`, aiohttp `ClientHttpProxyError`, curl exit 56 `curl: (56) CONNECT tunnel failed, response 407`; plain HTTP request line is absolute-form, HTTPS is `CONNECT 127.0.0.1:<port> HTTP/1.1`, and curl alone adds `Proxy-Connection` |
| Experiment B (`results/03_credentials.json`) | 21 cases (5 clients x 2 schemes x correct/wrong plus the urllib handler) x 5 = 105 | 21 of 21 identical; `user:p%40ss@` decodes to `user:p@ss` in 10 of 10 cells with 1 request to the proxy; `ProxyBasicAuthHandler` made 2 requests (first without a credentials header); a wrong password produced the same 407 and the same exception names, and aiohttp repeats the credentialed URL in its error text |
| Experiment C (`results/04_env.json`) | 18 environment cases x 5 clients x 5 runs = 450, aiohttp at its default `trust_env=False` | 90 of 90 identical and answered 200; 42 proxied, 48 direct; lower-case name wins when both are set; `REQUEST_METHOD` makes requests, httpx and urllib ignore upper-case `HTTP_PROXY`; `ALL_PROXY` is a fallback in requests, httpx and curl but not urllib; curl ignores upper-case `HTTP_PROXY`; exact IP and `*` bypass every client; CIDR bypasses requests and curl only; `0.0.1` bypasses requests, httpx and urllib but not curl; `localhost` is ignored by all four; a port entry bypasses httpx and urllib only |
| Experiment C, trust_env and session.proxies (`results/04_env.json`) | aiohttp `trust_env=True` 8 cases x 5 = 40 runs; `requests.Session.proxies` against `http_proxy` 1 case x 5 = 5 runs | aiohttp with `trust_env=True` reads `HTTP_PROXY`, `HTTPS_PROXY` and an exact `NO_PROXY` entry, not `ALL_PROXY`, not a CIDR entry and not a port entry; with `session.proxies = {'http': B}` and both `http_proxy` and `HTTP_PROXY` set to A, the request went to A in 5 of 5 runs |
| Experiment D (`results/05_cost.json`) | 6 layouts x 5 runs x 100 sequential requests = 3,000 requests | medians ms per request: direct http 0.396, proxied http 0.756 (100 requests to the proxy), direct https 0.467, proxied https one Session 0.518 (1 CONNECT), direct https fresh call 6.312, proxied https fresh tunnel 6.737 (100 CONNECT); the hop adds 0.360 ms, the tunnel 0.425 ms and the new TLS connection 5.845 ms |
| Quick fix (`results/06_quickfix.json`) | 5 layouts x 5 fresh interpreters = 25 | before exit 1 prints `HTTPError 407 Proxy Authentication Required`; after exit 0 prints `200 origin-ok`; handler `200 origin-ok requests 2`; requests trap `status 407 proxy says no` exit 0; curl trap `rc 0 body proxy says no` exit 0; 5 of 5 identical in each layout |
| Module (`results/08_module.json`) | proxyguard.py 49 checks x 5 fresh interpreters = 245, plus five stress runs | 49 of 49 as expected every run, 49 identical; stress 50 rounds of 200 resolutions per process (50,000 calls), 0 errors, median 21.3 ms (21.0-22.3) |
| Edge cases (`results/09_edges.json`) | 15 cases x 5 fresh interpreters = 75 | 15 of 15 identical: exception hierarchy per client, curl `--fail` on a plain 407 prints `exit 22 curl: (22) The requested URL returned error: 407`, a 407 without `Proxy-Authenticate` still gives `requests=407 urllib=HTTPError 407`, an origin 401 passes through the authenticated proxy as `status=401 body=who are you`, a proxy URL without a scheme fails as `ProxyError`, SOCKS without PySocks raises `InvalidSchema: Missing dependencies for SOCKS support.`, httpx `trust_env=False:status=200 trust_env=True:ConnectError` |
| Sources (`results/07_sources.json`, `results/11_upstream.json`) | 19 documentation passages (RFC 9110, RFC 9112, Python 3.12 urllib.request, httpx, requests, curl, aiohttp) and 6 CPython v3.12.16 source ranges | 25 of 25 verified verbatim against `sources/`; 9 of 9 files byte-identical to the live copies and 25 of 25 quotations present |

## Read an error you already have

`sandbox/proxyguard.py` is one standard-library module.

- `classify(value)` maps a status code or an exception from requests, httpx, urllib or
  aiohttp to `proxy_407`, `origin_401`, `tunnel_407`, `tunnel_failed`, `proxy_unreachable`,
  `connect_failed`, `http_error` or `ok`.
- `classify_curl(returncode, stderr="", http_code=None)` does the same for curl's exit code
  and stderr together with the status read with `-w %{http_code}`: a plain-HTTP 407 exits 0
  with the proxy's body, so that status turns it into `proxy_407`. The status may be the
  number 407 or the text curl prints (`"407"`, `" 407 "`); text that does not parse as a
  number is ignored, and `"000"` reads as 0. `--fail`'s exit 22 with a 407 in stderr is
  `proxy_407`, any other exit 22 is `http_error`, exit 56 is `tunnel_407` or
  `tunnel_failed`, exit 7 is `connect_failed`, exit 6 is `host_unresolved` and exit 5 is
  `proxy_unreachable`.
- `redact(url)` replaces the password in a proxy URL with `***`; `with_credentials(url,
  username, password)` inserts percent-encoded credentials and replaces existing userinfo.
- `bypasses(host, port, no_proxy)` resolves `NO_PROXY` entries: exact host, suffix, leading
  dot, `host:port`, CIDR and `*`.
- `env_proxy(scheme, host, port, environ=None)` is a standalone, opinionated helper with
  its own rules: lower case wins, upper-case `HTTP_PROXY` is dropped when `REQUEST_METHOD`
  is set, `ALL_PROXY` is a fallback, https never takes `HTTP_PROXY` and CIDR entries are
  matched. It is not a rule the clients share: urllib ignores `ALL_PROXY`, httpx and urllib
  ignore a CIDR entry, and curl reads no upper-case `HTTP_PROXY`.

## What it cannot tell you

- One Linux host (kernel 6.12.123-guest-1.2, x86_64, 4 CPUs, glibc 2.41) and one lab:
  two `http.server` origins on 127.0.0.1 (one plain, one TLS with a self-signed
  CN=localhost certificate, verification disabled in every client) and a custom
  threaded-socket proxy on 127.0.0.1 that answers 407 with
  `Proxy-Authenticate: Basic realm="proxyguard"` until it sees `Proxy-Authorization`.
  Not measured: Windows, macOS, IPv6, HTTP/2 proxies, proxies that intercept TLS, Digest,
  NTLM and Negotiate proxy authentication, SOCKS proxying beyond the missing-dependency
  error, PAC files, proxy chains, real network latency, Go, Node and browser clients,
  `session.trust_env=False` on requests, a per-request `proxies=` argument against the
  environment, and aiohttp's `trust_env=True` beyond the 8 cases listed.
- Five runs per cell are five runs, not a guarantee, and every timing is wall time on a
  shared 4-CPU host: read the cost table as a direction, not a benchmark.
- Message strings are what these versions print on this host after loopback ports are
  replaced with `<port>`; other versions reword their messages.
- The probes write their JSON into `results/` when rerun; the numbers here are the
  recorded ones. A different client version or proxy vendor can change which cell is
  `proxied` and which exception is raised.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages
and the source line extracts under `sources/` are third-party material kept for quotation
checks, outside the MIT license; see the repository `THIRD_PARTY.md`.
