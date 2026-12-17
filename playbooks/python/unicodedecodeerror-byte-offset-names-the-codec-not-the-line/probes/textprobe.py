"""Shared helpers for the text-decoding probes: the byte corpus, one decode cell, one summary."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
PY = sys.executable

CODECS = ["utf-8", "cp949", "euc-kr", "cp1252", "latin-1", "utf-16", "utf-8-sig"]

KOREAN = "안녕하세요, 반갑습니다.\n"


def _csv() -> bytes:
    rows = ["이름,부서,금액", "김민수,물류,120000", "이서연,회계,98000", ""]
    return "\n".join(rows).encode("cp949")


PAYLOADS: dict[str, dict] = {
    "utf8_korean": {"label": "Korean text written as UTF-8", "bytes": KOREAN.encode("utf-8")},
    "cp949_korean": {"label": "The same sentence written as cp949", "bytes": KOREAN.encode("cp949")},
    "cp949_csv": {"label": "A cp949 CSV export with a Korean header", "bytes": _csv()},
    "uhc_only": {"label": "A cp949-only syllable (똠) and an ASCII tail",
                 "bytes": "똠방".encode("cp949") + b" ok\n"},
    "cp1252_quote": {"label": "Windows-1252 curly quotes around ASCII",
                     "bytes": b'He said \x93hello\x94\n'},
    "cp1252_undefined": {"label": "The five bytes Windows-1252 leaves undefined",
                         "bytes": b"\x81\x8d\x8f\x90\x9d"},
    "png_header": {"label": "The first eight bytes of a PNG file",
                   "bytes": b"\x89PNG\r\n\x1a\n"},
    "truncated_utf8": {"label": "A UTF-8 syllable cut before its last byte",
                       "bytes": "가나".encode("utf-8")[:-1]},
    "overlong": {"label": "An overlong two-byte encoding of '/'",
                 "bytes": b"\xc0\xaf"},
    "surrogate": {"label": "A UTF-8 encoding of a lone surrogate",
                  "bytes": b"\xed\xa0\x80"},
    "five_byte": {"label": "A five-byte sequence UTF-8 never allowed",
                  "bytes": b"\xf8\x88\x80\x80\x80"},
    "utf8_bom": {"label": "A UTF-8 BOM before an ASCII object", "bytes": b"\xef\xbb\xbf{\"ok\":true}"},
    "utf16_bom": {"label": "One syllable written as UTF-16 with a BOM",
                  "bytes": "가".encode("utf-16")},
    "ascii_only": {"label": "Plain ASCII, valid under every codec", "bytes": b'{"ok":true}\n'},
    "mixed": {"label": "A file written half as UTF-8 and half as cp949",
              "bytes": "안녕".encode("utf-8") + "하세요".encode("cp949")},
    "offset_probe": {"label": "Forty ASCII bytes, one 0x89, then ten more",
                     "bytes": b"x" * 40 + b"\x89" + b"y" * 10},
}


def payloads() -> dict[str, dict]:
    return {key: {"label": value["label"], "bytes": value["bytes"]} for key, value in PAYLOADS.items()}


def write(name: str, data: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / name).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")


def summary(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 3), "min": round(min(values), 3),
            "max": round(max(values), 3), "n": len(values)}


def cell(data: bytes, codec: str) -> dict:
    """One decode attempt, described by the four fields the exception carries."""
    try:
        text = data.decode(codec)
    except UnicodeDecodeError as exc:
        return {"ok": False, "chars": None, "start": exc.start, "end": exc.end,
                "reason": exc.reason, "encoding": exc.encoding,
                "object_len": len(exc.object), "message": str(exc), "bom": False}
    except LookupError as exc:
        return {"ok": False, "chars": None, "start": None, "end": None,
                "reason": "no such codec", "encoding": codec, "object_len": len(data),
                "message": str(exc), "bom": False}
    return {"ok": True, "chars": len(text), "start": None, "end": None, "reason": None,
            "encoding": codec, "object_len": len(data), "message": None,
            "bom": text.startswith("\ufeff"), "text": text}


def run(code: str, env: dict | None = None, args: list[str] | None = None,
        timeout: float = 20.0) -> dict:
    """A child interpreter, so a print or an open() runs with the environment being tested."""
    command = [PY] + (args or []) + ["-c", code]
    done = subprocess.run(command, capture_output=True, timeout=timeout,
                          env=env if env is not None else None)
    err = done.stderr.decode("utf-8", "replace").strip().splitlines()
    return {"returncode": done.returncode, "stdout": done.stdout.decode("utf-8", "replace"),
            "stderr_lines": len(err), "stderr_first": err[0][:200] if err else "",
            "stdout_bytes": len(done.stdout)}
