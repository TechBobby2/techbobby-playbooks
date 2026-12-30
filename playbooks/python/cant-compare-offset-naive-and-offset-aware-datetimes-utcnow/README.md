# TypeError: can't compare offset-naive and offset-aware datetimes — one side has no tzinfo

Seven operations run on the same naive and aware datetime pair, five fresh child interpreters
each (35 runs), on Linux 6.12.123-guest-1.2 with CPython 3.12.16: four raise TypeError (three
`can't compare`, one `can't subtract`), `==` and `in` return False and a dict lookup raises
KeyError. In five runs each under five TZ values, `datetime.utcnow().timestamp()` was 0 s under
TZ=UTC and Europe/London in December, -3,600 s in London in July, -32,400 s under Asia/Seoul,
18,000 s under America/New_York (14,400 s in July) and -19,800 s under Asia/Kolkata. In sqlite3
an aware value stored with the default adapter raises ValueError on read when microsecond=0 and
comes back naive when microsecond=5. `sandbox/tzguard.py` makes the boundary explicit, and 67
pytest checks hold the records.

Article: <https://techbobby.com/cant-compare-offset-naive-and-offset-aware-datetimes-utcnow/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    67 passed

CPython 3.12 with pytest 8.3.4, standard library only; nothing needs the network. The 67 checks
are 58 replay checks and 9 live tests. Replay reads the 12 JSON records under `results/`,
verifies the 18 quotations in `sources/` (12 documentation passages and 6 CPython 3.12.16
source line ranges), and runs the tzguard.py module checks. Live (`tests/test_live.py`) runs
the recorded rules through fresh child interpreters: a mixed pair raises on `<` and returns
False on `==`, `utcnow().timestamp()` under TZ=Asia/Seoul is -32,400 s while London is 0 s in
December and -3,600 s in July, the quick fix switches the script from exit 1 to exit 0,
tzguard.py exits 0/2/3/1 for the four cases, strptime with a literal Z is naive, the default
sqlite3 converter drops `+00:00`, the custom adapter round-trips, and a DST fold pair gives
-3,600 s to `diagnose()` where CPython's own subtraction returns 0 s. The probes under
`probes/` are the harness that produced the records and are not run in CI.

## Expected output

    $ python3 sandbox/tzguard.py --a 2026-12-30T12:00:00Z --b 2026-12-30T12:00:00+09:00
    both-aware: a - b = 32400 s
    $ echo $?
    0

    $ python3 sandbox/tzguard.py --a 2026-12-30T12:00:00 --b 2026-12-30T12:00:00Z
    mixed: < raises TypeError, == returns False, - raises TypeError
    $ echo $?
    2

The exit code is the interface: 0 both-aware (or `--assume-hours` applied, or a single aware
value), 1 unreadable input or a usage error, 2 mixed, 3 a naive value with no aware counterpart
(a single naive value or two naive values). Pipeline the call on `0`:

    python3 sandbox/tzguard.py --a "$START" --b "$END" || exit 1

and the Quick fix in `sandbox/snippet_before.py` / `snippet_after.py` changes line 8:

    $ python3 sandbox/snippet_before.py
    TypeError: can't compare offset-naive and offset-aware datetimes
    $ python3 sandbox/snippet_after.py
    expired: False

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_ops.json`) | 7 operations x 5 child interpreters = 35 | 4 TypeError (3 compare, 1 subtract), 2 returned False, 1 KeyError; 7 of 7 identical in all 5 runs |
| Experiment B (`results/03_tz.json`) | 5 TZ values x 5 = 25 | UTC 0 s, Europe/London 0 s (Dec) and -3,600 s (Jul 1), Asia/Seoul -32,400 s, America/New_York 18,000 s (Jul 14,400 s), Asia/Kolkata -19,800 s; 5 of 5 identical |
| Experiment C (`results/04_sqlite.json`) | 3 inputs x 5 = 15 | naive reads back naive; aware microsecond=0 raises `ValueError: invalid literal for int() with base 10: b'00+00'`; aware microsecond=5 reads back naive, tzinfo None |
| Extra checks (`results/05_extra.json`) | astimezone vs replace 3 TZ x 5; utcnow warning 3 modes x 5; strptime | Seoul -32,400 s, New York 18,000 s, UTC 0 s; warning direct 1, import 0, import -W always 1; literal Z tzinfo None, %z UTC, fromisoformat UTC |
| Quick fix (`results/06_quickfix.json`) | 4 layouts x 3 TZ x 5 direct (60) and imported (60), plus 15 instant checks = 135 | before exit 1, after exit 0, replace and astimezone exit 0 (astimezone off by -32,400 s in Seoul); 12 of 12 direct and 12 of 12 imported cells identical |
| Safe round trip (`results/10_sqlite_safe.json`) | custom adapter/converter 4 cases x 5 = 20; integer epoch 3 TZ x 5 = 15 | aware values round-trip aware UTC, naive refused (`ValueError: refusing to store a naive datetime`), 0 DeprecationWarning lines, epoch reads the same in 3 TZ |
| Edge cases (`results/12_edges.json`) | 10 tzguard.py cases x 5 = 50 | 10 of 10 as expected; fold pair: CPython subtracts to 0 s, `diagnose()` -3,600 s, `compare()` -1 |
| repr and hash (`results/13_repr_hash.json`) | 5 child interpreters | naive repr has no tzinfo field, aware repr shows `tzinfo=datetime.timezone.utc`; hash(naive) == hash(aware) in 0 of 5, aware UTC vs +09:00 in 5 of 5 |
| Ecosystem (`results/14_ecosystem.json`) | pandas 3.1.1 x 5; import check | `Timestamp` naive until `tz_localize("UTC")`, `<` raises `Cannot compare tz-naive and tz-aware timestamps`, `==` False; django, boto3, botocore, psycopg, psycopg2 not installed here |
| Module (`results/07_module.json`) | 14 CLI rows, 21 function checks | 14 of 14 CLI rows and 21 of 21 checks as expected |
| Sources (`results/05_sources.json`) | 12 documentation passages, 6 source line ranges | 18 of 18 quotations verified |

## Read an error you already have

`sandbox/tzguard.py` is one standard-library module.

- `is_aware(value)`, `awareness(value)` and `require_aware(value, name="value")` name the two
  kinds and refuse a naive value; a date or any other non-datetime raises
  `TypeError: expected datetime, got date`.
- `to_utc(value, assume=None)` converts an aware value to UTC and raises on a naive one unless
  the caller passes `assume=` (a tzinfo, such as `timezone` or `ZoneInfo`). `timestamp_utc()`
  and `compare()` apply the same rule to epochs and ordering.
- `parse_utc(text)` is `fromisoformat()` followed by `require_aware()`. `diagnose(left, right)`
  returns `both-aware`, `mixed` or `both-naive` with the delta for the two comparable verdicts,
  converting both aware sides to UTC before subtracting; `describe(value)` reports the offset.
- CLI: `python3 sandbox/tzguard.py --a <iso> --b <iso>` (`--assume-hours N`, `--json`).
- `sandbox/safe_sqlite.py` registers an adapter that refuses a naive value and writes UTC text
  and a converter that calls `fromisoformat()`; note that `sqlite3.register_adapter()` is
  process-wide. `sandbox/repro_ops.py`, `repro_tz.py` and `repro_sqlite.py` are the three
  minimal reproductions.

## What it cannot tell you

- One host, one interpreter (CPython 3.12.16), one sqlite (3.46.1), the host's tzdata through
  TZ= and ZoneInfo. CPython 3.13, 3.14, PyPy, Windows and macOS were not run.
- Django, boto3 and psycopg are not installed here; their rows are documentation summaries.
  The pandas row was measured (3.1.1).
- The DST fold is measured for aware values and a ZoneInfo assume; the gap (a skipped wall
  clock) and any zone other than the five TZ values were not measured.
- Five identical runs are five runs, not a guarantee.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
the source line extracts under `sources/` are third-party material kept for quotation checks,
outside the MIT license; see the repository `THIRD_PARTY.md`.
