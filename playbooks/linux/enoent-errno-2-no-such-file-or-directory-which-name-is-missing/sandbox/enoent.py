"""Name the resource an ENOENT error is actually about.

Standard library only. `diagnose()` takes the errno and the filename Python put on the
error, plus the call that raised it, and returns one of the verdicts in KINDS with a
sentence that says which name to fix.

    python3 enoent.py --errno 2 --filename 'out/a.txt'
    python3 enoent.py --errno 2 --filename './run.sh' --call exec --json
"""
from __future__ import annotations

import argparse
import errno as errno_mod
import json
import os
import re
import shutil
import struct
import sys
import unicodedata

ENOENT = errno_mod.ENOENT
ENOTDIR = errno_mod.ENOTDIR
EACCES = errno_mod.EACCES
ELOOP = errno_mod.ELOOP

KINDS = (
    "not-enoent",
    "deleted-cwd",
    "empty-path",
    "argv-string-command",
    "missing-cwd",
    "missing-program",
    "broken-symlink",
    "missing-shebang-interpreter",
    "crlf-shebang",
    "missing-elf-interpreter",
    "tilde-not-expanded",
    "trailing-whitespace",
    "unicode-normalization",
    "relative-to-script",
    "missing-parent",
    "missing-file",
    "unclassified",
)

CALLS = ("open", "chdir", "exec", "subprocess", "getcwd")

SHEBANG_MAX = 256          # Linux BINPRM_BUF_SIZE is 256 on 6.12
PT_INTERP = 3


def _shebang_line(path: str) -> str | None:
    """Return the first line after #! with its CR kept, or None."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(SHEBANG_MAX)
    except OSError:
        return None
    if not head.startswith(b"#!"):
        return None
    return head.split(b"\n", 1)[0][2:].strip(b" \t").decode("utf-8", "replace")


def _read_shebang(path: str) -> str | None:
    """Return the first token after #!, kept exactly as the kernel takes it."""
    line = _shebang_line(path)
    if not line:
        return None
    token = re.split(r"[ \t\x00]", line, maxsplit=1)[0]
    return token or None


def _nfc_match_on_disk(filename: str) -> str | None:
    """Return an os.listdir() entry whose NFC form equals filename's, or None."""
    folder = os.path.dirname(filename) or "."
    target = unicodedata.normalize("NFC", os.path.basename(filename))
    try:
        entries = os.listdir(folder)
    except OSError:
        return None
    for entry in entries:
        if unicodedata.normalize("NFC", entry) == target:
            return entry
    return None


def _elf_interpreter(path: str) -> str | None:
    """Return the PT_INTERP string of an ELF file, or None."""
    try:
        with open(path, "rb") as handle:
            ident = handle.read(64)
            if len(ident) < 64 or ident[:4] != b"\x7fELF":
                return None
            wide = ident[4] == 2
            endian = "<" if ident[5] == 1 else ">"
            if wide:
                phoff = struct.unpack_from(endian + "Q", ident, 32)[0]
                phentsize = struct.unpack_from(endian + "H", ident, 54)[0]
                phnum = struct.unpack_from(endian + "H", ident, 56)[0]
            else:
                phoff = struct.unpack_from(endian + "I", ident, 28)[0]
                phentsize = struct.unpack_from(endian + "H", ident, 42)[0]
                phnum = struct.unpack_from(endian + "H", ident, 44)[0]
            for index in range(min(phnum, 128)):
                handle.seek(phoff + index * phentsize)
                entry = handle.read(phentsize)
                if len(entry) < (48 if wide else 32):
                    break
                if struct.unpack_from(endian + "I", entry, 0)[0] != PT_INTERP:
                    continue
                if wide:
                    offset = struct.unpack_from(endian + "Q", entry, 8)[0]
                    size = struct.unpack_from(endian + "Q", entry, 32)[0]
                else:
                    offset = struct.unpack_from(endian + "I", entry, 4)[0]
                    size = struct.unpack_from(endian + "I", entry, 16)[0]
                handle.seek(offset)
                raw = handle.read(min(size, 4096))
                return raw.split(b"\x00", 1)[0].decode("utf-8", "replace")
    except (OSError, struct.error):
        return None
    return None


def _safe_cwd() -> tuple[str | None, int | None]:
    try:
        return os.getcwd(), None
    except OSError as exc:
        return None, exc.errno


def _lstat_probe(filename: str) -> tuple[bool | None, int | None]:
    """True if lstat sees the name, False if it is absent, None if the lookup failed."""
    try:
        os.lstat(filename)
        return True, None
    except (FileNotFoundError, NotADirectoryError):
        return False, None
    except OSError as exc:
        return None, exc.errno
    except ValueError:
        return None, None


def _lexists(filename: str | None) -> bool | None:
    if filename is None:
        return None
    return _lstat_probe(filename)[0]


def _exists(filename: str | None) -> bool | None:
    if filename is None:
        return None
    try:
        return os.path.exists(filename)
    except (OSError, ValueError, TypeError):
        return None


def _first_missing(path: str) -> str | None:
    """Return the shortest prefix of path that does not exist, or None."""
    if os.path.exists(path):
        return None
    parts = [part for part in path.split("/") if part]
    prefix = "/" if path.startswith("/") else ""
    for part in parts:
        prefix = prefix + part if prefix in ("", "/") else prefix + "/" + part
        if not os.path.exists(prefix):
            return prefix
    return path


def _has_no_directory(filename: str) -> bool:
    return "/" not in filename and (os.altsep is None or os.altsep not in filename)


def diagnose(errno: int | None, filename: str | None, *, call: str = "open",
             cwd: str | None = None, script: str | None = None) -> dict:
    """Return {'kind', 'detail', 'suggestion', 'lexists', 'exists'} for one error."""
    if isinstance(filename, (bytes, bytearray)):
        filename = os.fsdecode(bytes(filename))
    elif isinstance(filename, os.PathLike):
        filename = os.fsdecode(os.fspath(filename))
    verdict = {"errno": errno, "filename": filename, "call": call,
               "lexists": _lexists(filename), "exists": _exists(filename)}

    def out(kind: str, detail: str, suggestion: str) -> dict:
        verdict.update({"kind": kind, "detail": detail, "suggestion": suggestion})
        return verdict

    if errno == ENOTDIR:
        return out("not-enoent",
                   "errno 20 is ENOTDIR: a path component exists but is not a directory.",
                   "Inspect the first non-directory component of the path instead of "
                   "looking for a missing file.")
    if errno == ELOOP:
        return out("not-enoent",
                   "errno 40 is ELOOP: too many levels of symbolic links (a symlink loop).",
                   "Break the loop or point the link at a real file; the kernel reports "
                   "ELOOP for this name, not ENOENT.")
    if errno == EACCES:
        return out("not-enoent",
                   "errno 13 is EACCES: permission denied.",
                   "Check the file and directory permission bits; this is not a missing "
                   "file.")
    if errno != ENOENT:
        return out("not-enoent",
                   f"errno {errno} is not ENOENT; ENOENT is {ENOENT}.",
                   "Read the errno that was raised; this routine only classifies ENOENT.")

    if filename is None:
        cwd_now, cwd_errno = _safe_cwd()
        if cwd_now is None and cwd_errno == ENOENT:
            return out("deleted-cwd",
                       "No filename on the error and os.getcwd() also fails: the working "
                       "directory was removed.",
                       "chdir to a directory that still exists before calling getcwd() or "
                       "resolving relative paths.")
        if cwd_now is None:
            return out("unclassified",
                       f"No filename on the error and os.getcwd() failed with errno "
                       f"{cwd_errno}; the working directory could not be read.",
                       "Check the working directory path and its permissions before "
                       "resolving relative paths.")
        return out("unclassified",
                   f"No filename on the error, and the working directory ({cwd_now}) exists.",
                   "Print the traceback frame that raised; the name was not attached.")

    if filename == "":
        return out("empty-path",
                   "The path is the empty string.",
                   "Guard against an empty configuration value or argv element before "
                   "opening; an empty string is not a directory entry.")

    if (call == "subprocess" and any(char.isspace() for char in filename)
            and _has_no_directory(filename)):
        first = filename.split()[0]
        found = shutil.which(first)
        detail = (f"The error names the whole command line {filename!r} as one program "
                  "name")
        if found:
            detail += f"; {first!r} is a program on PATH ({found})."
        else:
            detail += f"; {first!r} is the first token, not a separate argument."
        return out("argv-string-command", detail,
                   "Pass a sequence (['ls', '-l']) with shell=False, or set shell=True "
                   "when you mean a shell command line.")

    if call == "chdir":
        return out("missing-cwd",
                   f"os.chdir could not enter {filename!r}; the directory does not exist.",
                   "Create the directory first or fix the path passed as the working "
                   "directory.")
    if call == "subprocess" and cwd is not None and filename == os.fspath(cwd):
        return out("missing-cwd",
                   f"subprocess could not enter cwd {filename!r}; the directory does not "
                   "exist.",
                   "Create the working directory before Popen, or pass cwd=None.")

    if verdict["lexists"] is None:
        _, probe_errno = _lstat_probe(filename)
        if probe_errno == EACCES:
            return out("unclassified",
                       f"{filename!r} could not be inspected: os.lstat raised "
                       "PermissionError (errno 13), so a directory on the way cannot be "
                       "searched and the name may exist.",
                       "Give the parent directory search permission (its x bit) and "
                       "retry; a failed lstat does not prove the name is missing.")
        if probe_errno is None:
            return out("unclassified",
                       f"{filename!r} could not be inspected: the name is not a valid "
                       "filesystem path (an embedded NUL byte?).",
                       "Remove the NUL byte or other invalid character from the name.")
        return out("unclassified",
                   f"{filename!r} could not be inspected: os.lstat failed with errno "
                   f"{probe_errno}.",
                   "Read the errno of the lstat call; this routine only classifies ENOENT.")

    if verdict["lexists"]:
        if not verdict["exists"]:
            stat_errno = None
            try:
                os.stat(filename)
            except OSError as exc:
                stat_errno = exc.errno
            if stat_errno == ELOOP:
                return out("unclassified",
                           f"{filename!r} is a symbolic link that loops back on itself: "
                           "os.stat raised ELOOP (errno 40), not a missing target.",
                           "Point the link at a real file or break the chain; the kernel "
                           "reports ELOOP for a loop, not ENOENT.")
            if stat_errno == EACCES:
                return out("unclassified",
                           f"{filename!r} exists as a symbolic link, but os.stat raised "
                           "PermissionError (errno 13); the target cannot be checked.",
                           "Check the directory permissions on the link's target path.")
            target = None
            try:
                target = os.readlink(filename)
            except OSError:
                pass
            return out("broken-symlink",
                       f"{filename!r} exists and is a symbolic link to {target!r}, which "
                       "does not exist.",
                       "Create the link target or point the link at a file that exists; "
                       "os.path.lexists() is True for this name.")
        if call in ("exec", "subprocess"):
            interpreter = _read_shebang(filename)
            if interpreter is not None:
                if interpreter.endswith("\r"):
                    return out("crlf-shebang",
                               f"The shebang line ends with CRLF; the kernel keeps the "
                               f"carriage return and looks for {interpreter!r}.",
                               "Convert the script to LF line endings (the interpreter path "
                               "must be '/bin/sh', not '/bin/sh\\r').")
                line = _shebang_line(filename)
                if line is not None and line.endswith("\r"):
                    parts = line.split(None, 1)
                    carried = parts[1] if len(parts) > 1 else interpreter
                    return out("crlf-shebang",
                               f"The shebang line ends with CRLF; the kernel runs "
                               f"{interpreter!r} and passes it the argument {carried!r}, so "
                               "the carriage return stays in the argument and the "
                               "interpreter exits 127 without raising a Python exception.",
                               "Convert the script to LF line endings (dos2unix script, or "
                               "sed -i 's/\\r$//' script); neither the interpreter nor its "
                               "argument may end in a carriage return.")
                if not os.path.exists(interpreter):
                    return out("missing-shebang-interpreter",
                               f"{filename!r} exists; its first line names {interpreter!r}, "
                               "which does not exist.",
                               "Install the interpreter or fix the shebang line; the kernel "
                               "reports ENOENT for the script, not for the interpreter.")
            loader = _elf_interpreter(filename)
            if loader is not None and not os.path.exists(loader):
                return out("missing-elf-interpreter",
                           f"{filename!r} exists; its ELF PT_INTERP names {loader!r}, which "
                           "does not exist.",
                           "Match the loader to the binary (base image or libc); the program "
                           "file itself is present.")
        return out("unclassified",
                   f"{filename!r} exists and was not classified further.",
                   "The name exists here; the failing lookup used another working directory "
                   "or permissions.")

    expanded = os.path.expanduser(filename)
    if filename == "~" or filename.startswith("~/") or expanded != filename:
        detail = "The path starts with a literal '~'; open() does not expand it."
        if expanded != filename and os.path.exists(expanded):
            detail += f" The expanded path {expanded!r} exists."
        elif filename.startswith("~/") and os.path.isdir("~"):
            detail += (" A directory named '~' exists in the working directory, so the "
                       "lookup searched that folder, not your home directory.")
        return out("tilde-not-expanded", detail,
                   "Call os.path.expanduser(filename) or build the path from "
                   "pathlib.Path.home().")
    stripped = filename.rstrip()
    if filename != stripped or "\n" in filename or "\r" in filename:
        tail = filename[len(stripped):]
        if tail:
            detail = f"The name ends with whitespace ({tail!r})."
        else:
            detail = "The name carries a newline or carriage return inside it."
        if stripped and stripped != filename and os.path.exists(stripped):
            detail += f" The name without it ({stripped!r}) exists."
        return out("trailing-whitespace", detail,
                   "Strip the value or remove the stray newline; print(repr(filename)) "
                   "shows it — the newline is in the string, not in the directory entry.")
    if unicodedata.normalize("NFC", filename) != unicodedata.normalize("NFD", filename):
        for form in ("NFC", "NFD"):
            candidate = unicodedata.normalize(form, filename)
            if candidate != filename and os.path.exists(candidate):
                return out("unicode-normalization",
                           f"The name is not in the form stored on disk; the {form} name "
                           f"{candidate!r} exists.",
                           "Compare unicodedata.normalize('NFC', entry) with your name over "
                           "os.listdir(), then open the entry as stored on disk (the "
                           f"{form} name here), not the string you rebuilt.")
        entry = _nfc_match_on_disk(filename)
        if entry is not None:
            return out("unicode-normalization",
                       f"The name is not in the form stored on disk; os.listdir() holds "
                       f"{entry!r}, which matches in NFC form.",
                       "Open the os.listdir() entry as stored on disk; normalising your own "
                       "string to NFC is not enough when the disk holds NFD.")
    if script is not None:
        base = os.path.dirname(os.path.abspath(os.fspath(script)))
        candidate = os.path.join(base, filename)
        if os.path.exists(candidate):
            return out("relative-to-script",
                       f"{filename!r} is not in the working directory but exists beside the "
                       f"script ({os.fspath(script)}).",
                       "Resolve relative data paths against __file__ "
                       "(Path(__file__).resolve().parent / name) or change the working "
                       "directory.")
    trimmed = filename.rstrip("/") if filename != "/" else filename
    parent = os.path.dirname(trimmed)
    if parent and not os.path.exists(parent):
        detail = f"The parent directory {parent!r} does not exist."
        first = _first_missing(parent)
        if first and first != parent:
            detail += f" The first component that is missing is {first!r}."
        return out("missing-parent", detail,
                   "Create the parent first (os.makedirs(parent, exist_ok=True) or "
                   "Path(parent).mkdir(parents=True)); open(..., 'w') creates only the last "
                   "component.")
    if call == "subprocess" and _has_no_directory(filename):
        return out("missing-program",
                   f"No program named {filename!r} was found on PATH; shutil.which() "
                   f"returned {shutil.which(filename)!r}.",
                   "Install the program, check the name with shutil.which(), or pass its "
                   "absolute path; subprocess searches PATH for a name without a directory "
                   "part.")
    where = f"in {parent!r}" if parent and parent != "." else "in the working directory"
    return out("missing-file",
               f"No directory entry named {filename!r} {where}.",
               "Check the spelling and the working directory; print os.getcwd() and "
               "os.listdir() next to the open() call.")


def classify(exc: BaseException, *, call: str = "open", cwd: str | None = None,
             script: str | None = None) -> dict:
    """diagnose() for a caught OSError."""
    return diagnose(getattr(exc, "errno", None), getattr(exc, "filename", None),
                    call=call, cwd=cwd, script=script)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Name the resource an ENOENT error is about")
    parser.add_argument("--errno", type=int, default=ENOENT)
    parser.add_argument("--filename", default=None)
    parser.add_argument("--call", choices=CALLS, default="open")
    parser.add_argument("--cwd", default=None)
    parser.add_argument("--script", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.filename is None and args.call != "getcwd":
        parser.error("--filename is required (omit it only with --call getcwd)")
    verdict = diagnose(args.errno, args.filename, call=args.call, cwd=args.cwd,
                       script=args.script)
    if args.json:
        print(json.dumps(verdict, ensure_ascii=False))
    else:
        print(f"{verdict['kind']}\t{verdict['filename']!r}\t{verdict['suggestion']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
