# [Errno 2] No such file or directory — when the file is right there

Fifteen fixtures run in fresh temporary folders, five times each (75 child interpreters), on
Linux 6.12.123-guest-1.2 with CPython 3.12.16: 14 raise errno 2 and one raises errno 20
(ENOTDIR), and in four of the fifteen the path on the exception exists as a link (`lexists`
True: a broken symlink, a missing shebang interpreter, a CRLF shebang and a missing ELF
loader). `sandbox/enoent.py` classifies one ENOENT into 17 verdicts,
`sandbox/unicode_lookup.py` opens an NFC name when the disk stores NFD, and 74 pytest checks
hold the records.

Article: <https://techbobby.com/enoent-errno-2-no-such-file-or-directory-which-name-is-missing/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    74 passed

CPython 3.12 with pytest 8.3.4; nothing needs the network. The 74 checks are 68 replay checks
and 6 live tests. Replay reads the 13 JSON records under `results/`, verifies the 26
quotations in `sources/` (11 documentation passages and 15 CPython 3.12.16 / Linux v6.12
source line ranges), and runs the classifier, the CLI and the fixture driver. Live
(`tests/test_live.py`) re-runs a few recorded rules in fresh temporary folders with the
runner's CPython 3.12: a missing file and a broken symlink raise errno 2 with the name on the
exception, the quick-fix script switches from exit 1 to exit 0, the Unicode helper opens an
NFD entry and raises `FileNotFoundError` with errno 2 and the full path, a CRLF env shebang
exits 127, and the string cases come back from `diagnose()`. The probes under `probes/` are
the harness that produced the records and are not run in CI.

## Expected output

    $ python3 sandbox/enoent.py --errno 2 --filename out/a.txt
    missing-parent	'out/a.txt'	Create the parent first (os.makedirs(parent, exist_ok=True) or Path(parent).mkdir(parents=True)); open(..., 'w') creates only the last component.

    $ python3 sandbox/enoent.py --errno 2 --filename data.txt --json
    {"errno": 2, "filename": "data.txt", "call": "open", "lexists": false, "exists": false, "kind": "missing-file", "detail": "No directory entry named 'data.txt' in the working directory.", "suggestion": "Check the spelling and the working directory; print os.getcwd() and os.listdir() next to the open() call."}

The plain mode prints one tab-separated line (verdict, filename, suggestion); `--json` prints
the dictionary. Without `--filename` the CLI exits 2 unless `--call getcwd`.

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_cases.json`) | 15 fixtures x 5 fresh folders = 75 child interpreters | 14 errno 2, 1 errno 20; 4 named a path that lexists; 1 no filename (deleted cwd); 1 empty string; 15 of 15 identical in all 5 runs |
| Experiment B (`results/03_calls.json`) | 11 triggers x 5 = 55 audit-hook calls | the call argument equals `e.filename` in 9 of 11; strace present but `PTRACE_TRACEME` refused (seccomp mode 2) |
| Experiment C (`results/04_exists.json`) | 6 fixtures x 5 = 30 runs as uid 1000 | `exists()` False 4 times; 1 of those opens with errno 13; `open()` ok in 1 |
| Quick fix (`results/06_quickfix.json`, `09_quickfix_noresolve.json`) | 8 ways of starting the script x 2 layouts x 5 = 80 runs; without `.resolve()` 8 x 5 = 40 | Before ok 2 of 8, After ok 8 of 8; without `.resolve()` 6 of 8 (the two symlink routes fail) |
| Missing program (`results/09_missing_tool.json`) | `subprocess.run(['definitely-missing-tool'])` x 5 | errno 2, filename is the bare name, lexists False, `shutil.which` None, verdict `missing-program` |
| NFC lookup (`results/10_nfc_lookup.json`) | NFD on disk with an NFC input x 5 | direct open errno 2; rebuilt NFC string errno 2; the `os.listdir()` match opened the file 5 of 5 |
| env CRLF (`results/12_env_crlf.json`) | `#!/usr/bin/env python3` saved with CRLF x 5 | no Python exception, exit code 127, first stderr line `env: 'python3\r': No such file or directory` |
| ls newline (`results/13_ls_newline.json`) | GNU ls 9.7 quoting of a newline file name x 5 | terminal `'nl.txt'$'\n'`; `ls -b` prints `nl.txt\n` |
| Module (`results/07_module.json`) | 15 fixtures, 10 CLI rows, 20 edge inputs | 15 of 15 classified with 17 verdicts; 10 CLI rows (8 exit 0, 2 exit 2); 20 of 20 edge inputs |
| Sources (`results/05_sources.json`) | 11 documentation passages, 15 source line ranges | 26 of 26 quotations verified |

## Read an error you already have

`sandbox/enoent.py` is one standard-library module.

- `diagnose(errno, filename, call="open", cwd=None, script=None)` returns a dict with `kind`,
  `detail`, `suggestion`, `lexists` and `exists`; `classify(exc, ...)` wraps a caught
  `OSError`. Bytes and `PathLike` filenames are decoded.
- The 17 verdicts: `not-enoent`, `deleted-cwd`, `empty-path`, `argv-string-command`,
  `missing-cwd`, `missing-program`, `broken-symlink`, `missing-shebang-interpreter`,
  `crlf-shebang`, `missing-elf-interpreter`, `tilde-not-expanded`, `trailing-whitespace`,
  `unicode-normalization`, `relative-to-script`, `missing-parent`, `missing-file`,
  `unclassified`.
- `sandbox/unicode_lookup.py` has one function, `open_by_nfc_name(folder, wanted)`: it
  compares `unicodedata.normalize("NFC", entry)` over `os.listdir(folder)` with the wanted
  name and opens the entry as stored on disk. When no entry matches it raises
  `FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), os.path.join(folder, wanted))`,
  so `errno` is 2 and `filename` is the full path.
- CLI: `python3 sandbox/enoent.py --errno 2 --filename out/a.txt` (`--call
  open|chdir|exec|subprocess|getcwd`, `--cwd`, `--script`, `--json`).

## What it cannot tell you

- One host, one interpreter (CPython 3.12.16), one filesystem (tmpfs) and an unprivileged
  uid. Windows, macOS, case-insensitive file systems, root and other ELF loaders were not
  measured.
- No syscall trace exists: strace could not attach because ptrace is blocked by the
  container's seccomp filter, and the substitute is a PEP 578 audit hook raised inside the
  call. CPython 3.13 was not run; its documentation wording and 3.13 branch source were read
  only.
- macOS-style NFD names were simulated by writing an NFD file name on Linux; the write path
  was not measured. `open_by_nfc_name()` reads one folder and does not recurse.
- GNU env's quoting of the CRLF argument differs between coreutils releases (`env: 'python3\r'`
  on coreutils 9.7 here, `env: $'python3\r'` on newer builds); the exit code 127 and the
  argument are the same. The two live tests accept either quoting.
- Five identical runs are five runs, not a guarantee.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
the source line extracts under `sources/` are third-party material kept for quotation checks,
outside the MIT license; see the repository `THIRD_PARTY.md`.
