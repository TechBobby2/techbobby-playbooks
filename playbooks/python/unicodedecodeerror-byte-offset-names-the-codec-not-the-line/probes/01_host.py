#!/usr/bin/env python3
"""The host the numbers come from: locale, the encodings this interpreter picked, the codecs."""
from __future__ import annotations

import codecs
import locale
import os
import platform
import sys
import sysconfig
import unicodedata
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import textprobe  # noqa: E402

INTERESTING = ["utf-8", "utf8", "UTF-8", "cp949", "uhc", "euc-kr", "ks_c_5601-1987", "cp1252",
               "latin-1", "iso-8859-1", "utf-16", "utf-8-sig", "gb18030", "cp932", "ascii",
               "idna", "punycode"]


def environment() -> dict:
    keys = ["LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "PYTHONIOENCODING", "PYTHONUTF8",
            "PYTHONCOERCECLOCALE", "PYTHONLEGACYWINDOWSSTDIO"]
    return {key: os.environ.get(key) for key in keys}


def locales() -> dict:
    out = {"preferred": locale.getpreferredencoding(False), "getencoding": locale.getencoding(),
           "filesystem": sys.getfilesystemencoding(), "default": sys.getdefaultencoding(),
           "stdout": sys.stdout.encoding, "stdout_errors": sys.stdout.errors,
           "utf8_mode": sys.flags.utf8_mode,
           "locale_ctype": locale.setlocale(locale.LC_CTYPE),
           "nl_langinfo": None}
    try:
        out["nl_langinfo"] = locale.nl_langinfo(locale.CODESET)
    except (AttributeError, ValueError):
        pass
    try:
        out["stdin"] = sys.stdin.encoding if sys.stdin else None
    except LookupError:
        out["stdin"] = None
    return out


def codec_table() -> dict:
    table = {}
    for name in INTERESTING:
        try:
            info = codecs.lookup(name)
            table[name] = {"canonical": info.name, "text": info._is_text_encoding}
        except LookupError:
            table[name] = {"canonical": None, "text": False}
    return table


def codec_reach() -> dict:
    """Which of the two Korean codecs decodes a superset of the other, byte by byte."""
    probe = "똠방".encode("cp949")
    out = {"cp949_only_bytes": probe.hex()}
    for name in ("cp949", "euc-kr", "cp1252", "latin-1"):
        try:
            out[name] = {"text": probe.decode(name)}
        except UnicodeDecodeError as exc:
            out[name] = {"reason": exc.reason, "start": exc.start}
    return out


def hangul_blocks() -> dict:
    """Where the first and last syllable of the two Korean tables sit in Unicode."""
    out = {}
    for char in ("가", "힣", "똠"):
        out[char] = {"codepoint": f"U+{ord(char):04X}", "name": unicodedata.name(char, "?")}
    return out


def main() -> None:
    record = {
        "platform": platform.platform(),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "cpus": os.cpu_count(),
        "python": platform.python_version(),
        "python_build": sys.version.split()[0],
        "implementation": platform.python_implementation(),
        "openssl": None,
        "libc": platform.libc_ver()[0] + " " + platform.libc_ver()[1],
        "prefix": sysconfig.get_config_var("prefix"),
        "environment": environment(),
        "locale": locales(),
        "codecs": codec_table(),
        "codec_reach": codec_reach(),
        "hangul": hangul_blocks(),
        "payloads": {key: {"label": value["label"], "bytes": value["bytes"].hex(),
                           "length": len(value["bytes"])}
                     for key, value in textprobe.payloads().items()},
    }
    textprobe.write("01_host.json", record)
    print(f"{record['platform']} · Python {record['python']} · "
          f"stdout {record['locale']['stdout']} · preferred {record['locale']['preferred']} · "
          f"{len(record['payloads'])} payloads")


if __name__ == "__main__":
    main()
