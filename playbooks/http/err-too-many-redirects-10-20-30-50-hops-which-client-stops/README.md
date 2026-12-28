# ERR_TOO_MANY_REDIRECTS: 10, 20, 30 or 50 hops — which client stops

One loopback chain server and six HTTP clients: where each client stops on the same redirect
chain, what it prints, which methods survive a 307 or 308, what the browser keeps of a 301 or
308, and the `hopscope.py` module that names the client from one error line and checks a hop
count against its cap.

Article: <https://techbobby.com/err-too-many-redirects-10-20-30-50-hops-which-client-stops/?v=5>

## Short answer

- **Six clients stop at six different hop counts on the same chain.** On a chain of N
  redirects (`/hop/N` -> `/hop/N-1`, `/hop/0` = 200) the largest chain followed was **10** for
  urllib, **30** for requests, **20** for httpx, **9** for aiohttp, **50** for curl and **19**
  for Chromium; the first failing chain was 11, 31, 21, 10, 51 and 20. Every cell agreed in
  5 of 5 runs. aiohttp and Chromium stop one hop before the number they document: aiohttp
  tests `redirects >= max_redirects` before following, Chromium decrements `redirect_limit_`
  from `kMaxRedirects = 20` and errors when it reaches zero. A two-URL loop (`/loop/a` <->
  `/loop/b`) ends at the same hop count for every client except urllib, which stops after 9
  requests because `max_repeats = 4` visits one URL.
- **One loop, six error texts, and only curl names the number.** requests
  `TooManyRedirects: Exceeded 30 redirects.`; httpx `TooManyRedirects: Exceeded maximum
  allowed redirects.`; curl `curl: (47) Maximum (50) redirects followed` (exit 47); urllib
  `HTTPError: HTTP Error 302: The HTTP server returned a redirect error that would lead to an
  infinite loop.`; aiohttp `TooManyRedirects` with status 0 and no number; Chromium
  `net::ERR_TOO_MANY_REDIRECTS`. Only curl's message carries its cap, and urllib's loop
  detector can fire on a straight chain.
- **301, 302 and 303 turn a POST into a GET everywhere; 307 and 308 keep the method and
  body.** With body `a=1` sent as POST, 301/302/303 arrived as GET with an empty body and
  307/308 as POST with `a=1` for requests, httpx, aiohttp, curl and a Chromium form submit.
  urllib is the outlier: on POST it raises HTTPError for 307 and 308 instead of resending.
- **Only urllib forwards Authorization to another port; four clients strip it.** requests,
  httpx, aiohttp and curl sent no Authorization to another port on 127.0.0.1 or to
  127.0.0.2, while urllib sent it everywhere. A hand-set `Cookie:` header behaves like any
  other header: requests and httpx rebuild Cookie from the jar and drop it even on the same
  port; aiohttp and curl forward it on the same port and drop it on another. A cookie stored
  through Set-Cookie (RFC 6265 §8.5: no isolation by port) is sent to both ports by requests,
  httpx, urllib, curl and aiohttp with `CookieJar(unsafe=True)`; aiohttp's default jar stores
  nothing for the IP literal `127.0.0.1`.
- **Chromium keeps a 301 or 308 in its cache and asks about a 302, 303 or 307 every time.**
  On the second visit to the source path a fresh Chromium context requested the source once
  after a 301 or 308 and twice after a 302, 303 or 307 (5 fresh contexts per row). A 301
  with `Cache-Control: no-store` or `max-age=0` was asked again, like a 302. A 301 already
  stored cannot be recalled from the browser: clear the browser cache first, then serve
  `no-store` while migrating.
- **The 40 ms gap between urllib and the other clients is Nagle against delayed ACK.**
  An 8-hop chain took a median 2.622 ms in urllib and 44.03 to 48.055 ms in the other four
  (5 clients x 5 sessions x 5 runs = 125 values). urllib opens 9 connections for 9 requests
  with `Connection: close`; the other four keep one connection open. With `TCP_NODELAY` on
  the server socket the keep-alive clients drop to 2.451-6.21 ms while urllib stays at
  2.961 ms; curl's process spawn costs 9.302 ms and does not explain the gap.
- **`hopscope.py` names the client and the gate from one error line.** `classify()` matches
  six patterns case-insensitively (curl's libcurl wording and Chromium's message with or
  without `net::` included); a text matching two clients raises `ValueError("ambiguous: multiple
  client redirect errors matched")`. `gate()` is `within` up to the largest chain followed
  and `over-cap` above it; a limit parsed from the message (or a custom setting) moves the
  edge by the same gap, and a limit of 0 is valid (`curl --max-redirs 0` prints
  `Maximum (0) redirects followed`, so 0 hops is `within` and 1 hop `over-cap`).

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    81 passed in 5.31s

CPython 3.12 with requests 2.34.2 and pytest 8.3.4 (`requirements.txt`); the live tests open
loopback sockets only. The 81 checks are 75 replay tests and 6 live tests. Replay reads the 13
JSON records under `results/`, verifies the 38 quotations in `sources/` (17 documentation
passages and 21 source line ranges), runs `hopscope.py` and its CLI in child interpreters, and
runs the two quick-fix scripts. Live (`tests/test_live.py`) starts the loopback chain server of
`probes/lab.py` and re-runs the recorded rules with the pinned clients: requests stops at the
31st hop with `Exceeded 30 redirects.`, its custom `max_redirects = 5` fails at 6, urllib
stops at the 11th hop and at a two-URL loop after 9 requests, requests turns POST into GET on
301/302/303 and keeps it on 307/308, and requests strips Authorization on another port while
urllib keeps it. The probes under `probes/` are the harness that produced the records and are
not run in CI; they also need httpx 0.28.1, aiohttp 3.14.5, curl 8.14.1 and Playwright with
Chromium 159 for the browser cells.

## Read a redirect error you already have

`sandbox/hopscope.py` is one file that uses only the standard library.

- `classify(text)` returns the client name (`urllib`, `requests`, `httpx`, `aiohttp`, `curl`,
  `chromium`) or `unknown`. Every pattern is tried, so two clients' errors in one text raise
  `ValueError("ambiguous: multiple client redirect errors matched")`.
- `parse_error(text)` returns `client`, `limit`, `largest_chain` and, for curl, `exit_code`
  47. The limit comes from the number in the message when there is one
  (`Maximum (20) redirects followed`, `Exceeded 5 redirects.`).
- `next_method(code, method)`, `body_kept(code)` and `followable(code, has_location)` answer
  the method table: 301/302/303 turn a non-safe method into GET, 307/308 keep it;
  `body_kept` is true only for 307 and 308; `followable` is true only for the five redirect
  codes with a Location.
- `gate(client, redirects, limit=None)` is `within` up to `LARGEST_CHAIN` (aiohttp 9,
  chromium 19) and `over-cap` above it. With `limit` the edge is that limit minus the same gap
  (`LIMITS` minus `LARGEST_CHAIN`, one hop for aiohttp and Chromium). A negative limit raises
  `ValueError("limit must be non-negative")`; 0 is accepted.
- `explain(text, redirects=None)` adds `gate` and one suggested action.

    $ python3 sandbox/hopscope.py
    requests limit 30  requests.exceptions.TooManyRedirects: Exceeded 30 redirects.
    httpx    limit 20  httpx.TooManyRedirects: Exceeded maximum allowed redirects.
    curl     limit 50  curl: (47) Maximum (50) redirects followed
    urllib   limit 10  urllib.error.HTTPError: HTTP Error 302: The HTTP server retu

    $ python3 sandbox/hopscope.py --text "requests.exceptions.TooManyRedirects: Exceeded 30 redirects." --redirects 31
    requests limit 30 largest chain 30: over-cap

    $ python3 sandbox/hopscope.py --code 307 --json
    {"code": 307, "next_method_from_POST": "POST", "body_kept": true}

    $ python3 sandbox/hopscope.py --text "curl: (47) Maximum (0) redirects followed" --redirects 0
    curl limit 0 largest chain 50: within

`--text` with `--redirects` prints one line; `--json` prints one dictionary; `--client`,
`--code` and `--exit-code` answer the other tables. An unknown or ambiguous text, a non-redirect
code or an unknown exit code exits 2.

## Quick fix

Two scripts in `sandbox/`, 32 lines each; line 8 differs (`proto = "http"` becomes
`proto = self.headers.get("X-Forwarded-Proto", "http")`) and line 11 is a comment that marks
the `http://` Location as local-only:

    proto = self.headers.get("X-Forwarded-Proto", "http")
    if proto != "https":
        self.send_response(302)
        # no TLS locally, so Location is http:// here; in production it is https://
        self.send_header("Location", f"http://{self.headers['Host']}{self.path}")

The loop is the one behind a TLS-terminating proxy: the proxy sets `X-Forwarded-Proto: https`
and the app looks only at its own plain-HTTP connection, so it sends the browser back to the
same URL forever. Before, the script prints nothing and exits 1 with
`requests.exceptions.TooManyRedirects: Exceeded 5 redirects.`; after, it prints `200 200 ok`
and exits 0; 5 of 5 runs each. The local run has no TLS, so its Location is `http://`; in
production the proxy terminates TLS and the Location is `https://`.

## What it measured

Host: Linux `6.12.123-guest-1.2`, x86-64, 4 CPUs, glibc 2.41, CPython 3.12.16, requests 2.34.2,
httpx 0.28.1, aiohttp 3.14.5, curl 8.14.1 (OpenSSL 3.5.10) and headless Chromium 159.0.8154.6,
all over loopback with no TLS, proxy or DNS.

| Client | Documented / shipped cap | Largest chain followed | First failing chain | Loop requests |
|---|---:|---:|---:|---:|
| urllib | 10 | 10 | 11 | 9 |
| requests | 30 | 30 | 31 | 31 |
| httpx | 20 | 20 | 21 | 21 |
| aiohttp | 10 | 9 | 10 | 10 |
| curl | 50 | 50 | 51 | 51 |
| Chromium | 20 | 19 | 20 | 20 |

- **Caps** (chains 1..60 searched, then 5 runs at the edge and 5 at the first failure):
  every cell identical in 5 of 5 runs. Custom limits keep the same edges except aiohttp:
  requests 5 -> 5/6, httpx 3 -> 3/4, aiohttp 3 -> 2/3, curl 3 -> 3/4, urllib 3 -> 3/4
  (cap / first failing).
- **Messages** (first failing chain x 5 runs): the paragraph in the short answer is the
  recorded text; each was identical in 5 of 5 runs.
- **Methods** (6 clients x 5 codes x 5 runs, body `a=1`): the table above.
- **Headers** (5 clients x 3 targets x 5 runs): the Authorization and hand-set Cookie
  columns are in `results/05_headers.json`; the stored-jar cells are in
  `results/10_cookie_jar.json`.
- **Browser cache** (Chromium 159, 7 rows x 5 fresh contexts): 301 and 308 cached; 302, 303,
  307, 301 + `no-store` and 301 + `max-age=0` asked again.
- **Timing** (8-hop chain, 5 clients x 5 sessions x 5 runs = 125 values, median ms): urllib
  2.622, requests 47.94, httpx 48.055, aiohttp 44.03, curl 48.023. `results/09_timing_cause.json`
  holds the cause probe: connections per client (urllib 9 with `Connection: close`, the other
  four 1), medians with and without `TCP_NODELAY`, a single `/hop/0`, the median at every
  chain length 0..8 and a requests header/body split (headers 2.076 ms, body 41.941 ms after
  one redirect; 1.052 / 0.031 ms with no redirect; 1.313 / 0.026 ms with `TCP_NODELAY`).
- `results/` holds the 13 probe records (`01_host`, `02_caps`, `03_messages`, `04_methods`,
  `05_headers`, `06_browser_cache`, `06_sources`, `07_timing`, `07_module`, `08_quickfix`,
  `09_timing_cause`, `10_cookie_jar`, `10_snippets`); `sources/` holds 10 documentation files
  (RFC 9110, RFC 9111, RFC 6265, the Fetch Standard, the requests, httpx, aiohttp and urllib
  docs, the curl manual and curl error list) and 14 source files (CPython 3.12.16, requests
  2.34.2, httpx 0.28.1, aiohttp 3.14.5, Chromium 159) — 38 verified quotations.

## What it cannot tell you

- One host, one kernel, one loopback server: no TLS, no reverse proxy, no DNS, no wide-area
  latency, and the caps are the defaults of the versions named above; another release can
  change any of them. Chromium was the only browser (the measured edge is a `page.goto`
  navigation through `NavigationURLLoaderImpl`, not a subresource fetch); Firefox and Safari
  were not run.
- The timing numbers are loopback medians that include client setup per run (curl spawns a
  process) and the Nagle reading comes from the socket-level experiment without packet
  capture.
- `hopscope.py` reads one English error line per call from the six clients in `LIMITS`; a
  message in another language, a Go or Java client, or a chained traceback with two errors
  raises `ValueError` rather than guessing. It sends no requests and reads no limits itself.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
the source line extracts under `sources/` are third-party material kept for quotation checks,
outside the MIT license; see the repository `THIRD_PARTY.md`.
