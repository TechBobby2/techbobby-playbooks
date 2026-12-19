# UnicodeDecodeError: the byte offset names the codec, not the line

Sixteen byte strings under seven codecs, one 200,007-byte log with a single bad byte, and sixteen
child interpreters started under different environment variables — the exception's four fields read
against the run that produced them, with a module that turns them into a finding.

## Short answer

- **A `0x89` at offset 0 is the first byte of the PNG signature.** The most common cause of
  `'utf-8' codec can't decode byte 0x89 in position 0: invalid start byte` is opening a PNG or
  another binary file as text; check the file signature before blaming the codec. Once the input
  is text, an `invalid start byte` or `illegal multibyte sequence` means the declared codec and
  the writer's encoding differ.
- **The reason decides the repair, not the codec.** Eight reason strings over the 55 refusals in the
  corpus: `invalid start byte` and `illegal multibyte sequence` say the bytes came from another
  encoder (identify the writer), `unexpected end of data` and `truncated data` say the payload was
  cut (refetch), and a table hole is the only case that quarantines.
- **`start` is a byte index inside `object`, and for a text stream `object` is one 8,192-byte
  buffer.** The single bad byte at offset 123,405 was reported at `start` 525, and the reader had
  yielded 2,457 lines while the byte sits on line 2,468: the lines of the failing piece never
  reached the caller. Count newlines on the bytes, and the line falls out of the offset.
- **A decode that returns text proves nothing.** cp1252 accepted 15 of the 16 payloads, the UTF-8
  Korean sentence among them, and returned characters nobody typed; 5 of the 7 codecs accepted that
  same sentence. Two accepting candidates is the normal case, which is why `choose()` names a codec
  only when exactly one accepts the bytes.
- **Chunk size decides whether you see the failure.** A valid 30-byte Korean payload failed in 30 of
  30 chunks at one byte per chunk and in 8 of 8 at four, and the naive offset moved with the size
  (0, 3, 6, 15, then the true 21) where an incremental decoder reported 21 every time.
- **`replace` and `ignore` delete distinctions, not just characters.** Two keys one byte apart
  decoded to the same string and the dictionary held 1 entry; `surrogateescape` kept both and was
  the only handler whose result encoded back to the original 22 bytes, and only with the same
  handler on the write side.
- **An ASCII codec in the message is about the environment.** With the C-locale coercion and the
  UTF-8 mode both off, stdout was `ascii` and the print and the file write both raised;
  `-X warn_default_encoding` names the `open()` with no `encoding=` instead, and `-X dev` does not
  switch it on.

## Run it

    python3 -m pytest tests -q

    57 passed in 0.04s

No third-party packages: the module and its tests use the standard library, and Python 3.12 is
enough. `scratch/` holds the one 200,007-byte log that the offset test reads; probe 05 rebuilds it
byte for byte. The probes need Linux and run in the article's order, each writing its record under
`results/`:

    for n in 01_host 02_codecs 03_chunks 04_handlers 05_locate 06_stdout 07_sources 08_warn_encoding
    do
        python3 "probes/$n.py" || exit 1
    done

## Classify an exception you already have

`textdecode.describe()` is the classifier: it takes the exception and returns a `Finding` with the
kind, the action, the codec, the offset, the refused byte and a one-sentence detail, and
`Finding.line()` writes the whole thing as one log line. Its own output on a PNG header read as
text:

    $ python3 -c "import sys; sys.path.insert(0,'sandbox'); import textdecode as td; print(td.analyze(bytes.decode, b'\x89PNG', 'utf-8')['finding'].line())"
    utf-8 rejected byte 0x89 at offset 0 (invalid start byte); identify_writer: A byte that cannot begin a character in the declared codec: the bytes were written by another codec, or the file is not text.

Six corpus payloads through the same call, the module's output and not a summary:

| Call | kind | action | offset |
|---|---|---|---|
| `b"\x89PNG"`, utf-8 | `wrong_codec` | `identify_writer` | 0 |
| `가` cut before its last byte, utf-8 | `truncated` | `refetch` | 3 |
| `b"\x81"`, cp1252 | `corrupt` | `quarantine` | 0 |
| `똠` in cp949 bytes, euc-kr | `wrong_codec` | `identify_writer` | 0 |
| `b"\xed\xa0\x80"`, utf-8 | `wrong_codec` | `identify_writer` | 0 |
| `b'He said \x93hello\x94'`, utf-8 | `wrong_codec` | `identify_writer` | 8 |

Two of the six are not a codec question at all, and a reader that treats every exception as an
encoding problem answers `wrong_codec` for both; the action column is what a runbook switches on.
The fourth kind, `unknown`, is what a reason outside the table returns, and it travels with
`inspect`.

Four helpers finish the module. `line_of()` counts newlines before the offset on bytes
(`data.count(b"\n", 0, offset) + 1`); `byte_probe()` returns the byte, its hex and 24 bytes of
context with the line already computed; `decode_stream()` carries a chunk's tail through an
incremental decoder and raises `StreamDecodeError`, which keeps the chunk's own `start` beside
`offset`, the position in the whole stream; `preserving()` decodes with `surrogateescape` and proves
the round trip in the same call.

    python3 -c "import sys; sys.path.insert(0,'sandbox'); import textdecode as td; data=open('scratch/orders-2026-12-17.log','rb').read(); print(td.analyze(bytes.decode, data, 'utf-8')['finding'].offset, td.byte_probe(data, 123405)['line'])"
    123405 2468

## What it measured

Sixteen payloads, seven codecs, five runs each: 112 cells, 55 refusals, 8 reason strings, and every
cell identical across its runs. Four of the seven codec columns, with `ok` or the reason and the
offset where the decode stopped:

| Payload | utf-8 | cp949 | cp1252 | utf-16 |
|---|---|---|---|---|
| Korean sentence, UTF-8 bytes | ok | illegal sequence @0 | ok | ok |
| The same sentence, cp949 bytes | invalid start @0 | ok | ok | illegal encoding @12 |
| A cp949-only syllable (`똠`) | invalid start @0 | ok | ok | ok |
| Curly quotes from Windows-1252 | invalid start @8 | illegal sequence @14 | ok | ok |
| The bytes cp1252 leaves undefined | invalid start @0 | incomplete @4 | undefined char @0 | truncated @4 |
| The first eight bytes of a PNG | invalid start @0 | ok | ok | ok |
| A syllable cut before its last byte | cut at end @3 | illegal sequence @2 | ok | truncated @4 |
| A UTF-8 encoding of a lone surrogate | invalid cont. @0 | illegal sequence @0 | ok | truncated @2 |
| A UTF-8 BOM before an ASCII object | ok + BOM | illegal sequence @2 | ok | ok |
| Half UTF-8, half cp949 | invalid cont. @6 | illegal sequence @0 | ok | ok |

Read down the utf-8 column and the corpus looks broken; read across and each string is an ordinary
file written by a tool that chose its own codec. The column that looks healthy is the one to
distrust: cp1252 has a meaning for almost every byte, so it answers anyone's UTF-8 without a word.

The offset, on the 4,000-line log: the byte route named 123,405 in 0.082 ms (median of five runs,
0.081 to 0.250 ms) and the line 2,468; the text reader named 525 inside an 8,192-byte object and
2,457 delivered lines, and `tell()` afterwards raised `telling position disabled by next() call`.
Scanning every bad offset by decoding from each failure onward found 1 offset in 0.202 ms. With one
and two bytes carried by the decoder, the object grew to 8,193 and 8,194 bytes, `start` stayed 3 and
the absolute position moved back to 8,194 and 8,193.

Seven handlers on one 22-byte payload, five runs each:

| Handler | Characters | Round trip | Write as UTF-8 | U+FFFD or error |
|---|---|---|---|---|
| `strict` | — | — | — | raises `UnicodeDecodeError` |
| `replace` | 20 | no | ok | 3 |
| `ignore` | 17 | no | ok | 0 |
| `backslashreplace` | 29 | no | ok | 0 |
| `namereplace` | — | — | — | raises `TypeError` |
| `surrogateescape` | 20 | yes | `UnicodeEncodeError`: surrogates not allowed | 0 |
| `xmlcharrefreplace` | — | — | — | raises `TypeError` |

Two handlers that work on encoding do not work on decoding at all: `namereplace` and
`xmlcharrefreplace` both raised `TypeError` when handed to `decode()`. Code that shares one handler
name between a read path and a write path walks into that.

The environment, from 16 launches of a child interpreter (five runs each) and 6 more for the
warning: a child with nothing set read UTF-8; with `PYTHONCOERCECLOCALE=0` and `PYTHONUTF8=0` both
set, stdout was `ascii`, the preferred encoding `ANSI_X3.4-1968`, and the print and the file write
both raised; `PYTHONIOENCODING=ascii` broke the print while the file kept the locale's encoding. As
the only rescue the coercion left `getencoding()` at UTF-8 with the mode flag at 0, and the mode
alone left `getencoding()` at `ANSI_X3.4-1968` with `LC_CTYPE` unset — the locale travels down a
process tree, the mode is decided again by every interpreter. `-X warn_default_encoding` warned at
every bare `open()` and `-W error::EncodingWarning` turned that into a failure; `-X dev` stayed
silent.

`results/` holds the nine probe records and `sources/` the eight documentation pages (15 quoted
sentences, each verified against the downloaded page by `07_sources.py`).

## What it cannot tell you

- One host, one interpreter: Linux 6.12.118-guest-1.2, glibc 2.41, CPython 3.12.16, 4 vCPUs.
  Windows code pages other than cp1252, ICU and browser decoders, streaming protocols that recover
  from bad bytes, and any scheme that guesses a codec per line were not exercised.
- No frequency. The sixteen payloads are built in a probe to be adversarial, one per case a
  pipeline produces; the matrix shows which tables accept which bytes, not how often each case
  happens in the wild, and nothing here is a benchmark.
- The 8,192 is `io.TextIOWrapper`'s own read size, not a promise about any chunk size, and a piece
  can be a few bytes longer while the decoder holds an unfinished character. That the carried bytes
  sit inside `start` is CPython's implementation; the lengths are measured.
- The three carry rows are one decode each, because nothing in them is timed. Every timed figure is
  a median of five runs.
- The environment rows are one interpreter's version of documented behaviour. PEP 686 records that
  Python 3.15 makes UTF-8 mode the default, so the same launch on another version can land
  elsewhere; the quoted sentences are in `sources/` and stay true as quotations, not as predictions.
- The log is synthetic: 4,000 ASCII order lines with one `0x89` pasted into a note field, built by
  probe 05. It reproduces the offset arithmetic, not one production incident.

The folder here is the article's download: eight probes, the module, its tests, the recorded JSON
and the eight documentation pages. The same files as a zip:
<https://techbobby.com/wp-content/uploads/2026/12/unicode-decode-records-1.zip>.

Article: <https://techbobby.com/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/>
