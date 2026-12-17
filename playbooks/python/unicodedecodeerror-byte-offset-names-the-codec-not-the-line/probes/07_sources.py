#!/usr/bin/env python3
"""Verify every quotation against the downloaded documentation page."""
from __future__ import annotations

import hashlib
import html
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
SOURCES = HERE.parent / "sources"
sys.path.insert(0, str(HERE))
import textprobe  # noqa: E402

QUOTES = [
    ("codecs_replace", "python-codecs.html", "https://docs.python.org/3/library/codecs.html",
     "Replace with a replacement marker. On encoding, use ? (ASCII character)."),
    ("codecs_ignore", "python-codecs.html", "https://docs.python.org/3/library/codecs.html",
     "Ignore the malformed data and continue without further notice."),
    ("codecs_surrogateescape", "python-codecs.html",
     "https://docs.python.org/3/library/codecs.html",
     "On decoding, replace byte with individual surrogate code ranging from U+DC80 to U+DCFF."),
    ("codecs_backslashreplace", "python-codecs.html",
     "https://docs.python.org/3/library/codecs.html",
     "Replace with backslashed escape sequences."),
    ("py_unicode_error", "python-exceptions.html",
     "https://docs.python.org/3/library/exceptions.html",
     "For example, err.object[err.start:err.end] gives the particular invalid input that the "
     "codec failed on."),
    ("py_start", "python-exceptions.html", "https://docs.python.org/3/library/exceptions.html",
     "The first index of invalid data in object."),
    ("open_default", "python-functions.html", "https://docs.python.org/3/library/functions.html",
     "In text mode, if encoding is not specified, UTF-8 is used by default; if Python UTF-8 Mode "
     "is disabled, locale.getencoding() is called to get the current locale encoding."),
    ("io_utf8_default", "python-io.html", "https://docs.python.org/3/library/io.html",
     "Python 3.15 made Python UTF-8 Mode the default."),
    ("io_utf8_forces", "python-io.html", "https://docs.python.org/3/library/io.html",
     "Python UTF-8 Mode ignores the locale encoding and forces the use of UTF-8."),
    ("cmd_ioencoding", "python-cmdline.html", "https://docs.python.org/3/using/cmdline.html",
     "If this is set before running the interpreter, it overrides the encoding used for "
     "stdin/stdout/stderr"),
    ("cmd_coerce", "python-cmdline.html", "https://docs.python.org/3/using/cmdline.html",
     "If set to the value 0, causes the main Python command line application to skip coercing "
     "the legacy ASCII-based C and POSIX locales to a more capable UTF-8 based alternative."),
    ("locale_preferred", "python-locale.html", "https://docs.python.org/3/library/locale.html",
     "Return the locale encoding used for text data, according to user preferences."),
    ("pep686_abstract", "pep-0686.html", "https://peps.python.org/pep-0686/",
     "With this change, Python consistently uses UTF-8 for default encoding of files, stdio, "
     "and pipes."),
    ("cmd_warn_encoding", "python-cmdline.html",
     "https://docs.python.org/3/using/cmdline.html",
     "EncodingWarning when the locale-specific default encoding is used for opening "
     "files"),
    ("pep597_default", "pep-0597.html", "https://peps.python.org/pep-0597/",
     "The warning is disabled by default."),
]


def normalized_html(path: pathlib.Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    return " ".join(html.unescape(text).split())


def line_of(path: pathlib.Path, quote: str) -> int:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    wanted = quote.split()
    for number, line in enumerate(lines, start=1):
        if all(word in " ".join(lines[max(0, number - 3):number + 3]).split()
               for word in wanted[:1]):
            if wanted[0] in " ".join(line.split()):
                return number
    return 0


def main() -> None:
    quotes, files, missing = {}, {}, []
    for key, filename, url, quote in QUOTES:
        path = SOURCES / filename
        raw = path.read_bytes()
        files[filename] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                           "url": url}
        text = normalized_html(path)
        index = text.find(quote)
        found = index >= 0
        quotes[key] = {"kind": "documentation", "file": filename, "url": url, "quote": quote,
                       "verified": found, "offset": index if found else None,
                       "line": line_of(path, quote) if found else None}
        if not found:
            missing.append(key)
        print(f"{key:24} {'ok' if found else 'MISSING':8} {filename}")
    if missing:
        raise SystemExit("missing quotations: " + ", ".join(missing))
    textprobe.write("07_sources.json", {"files": files, "quotes": quotes,
                                        "checked": len(quotes)})
    print(f"{len(quotes)} quotations verified in {len(files)} files")


if __name__ == "__main__":
    main()
