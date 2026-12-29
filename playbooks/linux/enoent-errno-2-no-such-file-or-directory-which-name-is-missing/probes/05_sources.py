#!/usr/bin/env python3
"""Verify every documentation passage and source line range quoted on the page."""
from __future__ import annotations

import html
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DOCS_DIR = ROOT / "sources" / "docs"
SRC_DIR = ROOT / "sources" / "src"
OUT = ROOT / "results" / "05_sources.json"


def tidy_doc(text: str) -> str:
    """Undo the space that tag-stripping leaves before closing punctuation."""
    text = re.sub(r"\s+([,;:!?)\]]|¶)", lambda match: match.group(1), text)
    return re.sub(r"\s+\.(?!\.)", ".", text)


def clean_text(name: str) -> str:
    text = (DOCS_DIR / name).read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.S)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text)
    return tidy_doc(text)


DOCS = [
    ("exceptions_fnf", "Python 3.12 Library Reference, FileNotFoundError",
     "library_exceptions.html",
     "Raised when a file or directory is requested but doesn’t exist. Corresponds to "
     "errno ENOENT."),
    ("errno_enoent", "Python 3.12 Library Reference, errno.ENOENT",
     "library_errno.html",
     "No such file or directory. This error is mapped to the exception FileNotFoundError."),
    ("exists_doc", "Python 3.12 Library Reference, os.path.exists",
     "library_os_path.html",
     "Return True if path refers to an existing path or an open file descriptor. Returns "
     "False for broken symbolic links. On some platforms, this function may return False "
     "if permission is not granted to execute os.stat() on the requested file, even if "
     "the path physically exists."),
    ("lexists_doc", "Python 3.12 Library Reference, os.path.lexists",
     "library_os_path.html",
     "Return True if path refers to an existing path, including broken symbolic links."),
    ("chdir_doc", "Python 3.12 Library Reference, os.chdir",
     "library_os.html", "Change the current working directory to path."),
    ("exec_family_doc", "Python 3.12 Library Reference, os.execv",
     "library_os.html",
     "These functions all execute a new program, replacing the current process; they do "
     "not return."),
    ("subprocess_cwd_doc", "Python 3.12 Library Reference, subprocess",
     "library_subprocess.html",
     "If cwd is not None, the function changes the working directory to cwd before "
     "executing the child. cwd can be a string, bytes or path-like object."),
    ("shebang_doc", "Python 3.12 Using Python on Unix, shebang line",
     "using_unix.html",
     "A good choice is usually #!/usr/bin/env python3 which searches for the Python "
     "interpreter in the whole PATH."),
    ("open_doc", "Python 3.12 Library Reference, open()",
     "library_functions.html",
     "file is a path-like object giving the pathname (absolute or relative to the current "
     "working directory) of the file to be opened or an integer file descriptor of the "
     "file to be wrapped."),
    ("access_doc", "Python 3.12 Library Reference, os.access",
     "library_os.html",
     "mode should be F_OK to test the existence of path, or it can be the inclusive OR of "
     "one or more of R_OK, W_OK, and X_OK to test permissions."),
    ("pathlib_exists_doc", "Python 3.12 Library Reference, Path.exists",
     "library_pathlib.html",
     "Return True if the path points to an existing file or directory."),
]

SOURCE_QUOTES = [
    ("exceptions_errnomap", "CPython 3.12.16 Objects/exceptions.c", "Objects_exceptions.c",
     3754, 3772, "ADD_ERRNO(FileNotFoundError, ENOENT);"),
    ("exceptions_oserror_str", "CPython 3.12.16 Objects/exceptions.c", "Objects_exceptions.c",
     2016, 2032, "[Errno %S] %S: %R"),
    ("fileio_open", "CPython 3.12.16 Modules/_io/fileio.c", "Modules__io_fileio.c", 383, 401,
     "PyErr_SetFromErrnoWithFilenameObject(PyExc_OSError, nameobj);"),
    ("fileutils_open", "CPython 3.12.16 Python/fileutils.c", "Python_fileutils.c", 1642, 1653,
     "fd = open(pathname, flags);"),
    ("genericpath_exists", "CPython 3.12.16 Lib/genericpath.py", "Lib_genericpath.py", 16, 22,
     "except (OSError, ValueError):"),
    ("posixpath_lexists", "CPython 3.12.16 Lib/posixpath.py", "Lib_posixpath.py", 201, 207,
     "os.lstat(path)"),
    ("posix_chdir", "CPython 3.12.16 Modules/posixmodule.c", "Modules_posixmodule.c", 3316, 3340,
     "return path_error(path);"),
    ("posix_execv", "CPython 3.12.16 Modules/posixmodule.c", "Modules_posixmodule.c", 6662, 6678,
     "posix_error();"),
    ("posix_execve", "CPython 3.12.16 Modules/posixmodule.c", "Modules_posixmodule.c", 6756, 6765,
     "posix_path_error(path);"),
    ("posix_error", "CPython 3.12.16 Modules/posixmodule.c", "Modules_posixmodule.c", 1672, 1676,
     "return PyErr_SetFromErrno(PyExc_OSError);"),
    ("posix_path_error", "CPython 3.12.16 Modules/posixmodule.c", "Modules_posixmodule.c",
     1750, 1754, "posix_path_object_error(path->object)"),
    ("subprocess_filename", "CPython 3.12.16 Lib/subprocess.py", "Lib_subprocess.py", 1941, 1957,
     "err_filename = cwd"),
    ("subprocess_audit", "CPython 3.12.16 Lib/subprocess.py", "Lib_subprocess.py", 1820, 1823,
     'sys.audit("subprocess.Popen", executable, args, cwd, env)'),
    ("binfmt_script", "Linux v6.12 fs/binfmt_script.c", "fs_binfmt_script.c", 125, 137,
     "file = open_exec(i_name);"),
    ("binfmt_elf", "Linux v6.12 fs/binfmt_elf.c", "fs_binfmt_elf.c", 893, 897,
     "interpreter = open_exec(elf_interpreter);"),
]


def main() -> None:
    quotes = []
    missing = []
    for key, page, name, must in DOCS:
        text = clean_text(name)
        shown = tidy_doc(must)
        found = shown in text
        quotes.append({"key": key, "page": page, "file": name, "must": must,
                       "quote": shown, "found": found})
        if not found:
            missing.append({"key": key, "kind": "doc"})
    source_quotes = []
    for key, page, name, start, end, must in SOURCE_QUOTES:
        lines = (SRC_DIR / name).read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start - 1:end]
        joined = "\n".join(chunk)
        found = must in joined
        source_quotes.append({"key": key, "page": page, "file": name, "start": start,
                              "end": end, "must": must, "lines": chunk, "found": found})
        if not found:
            missing.append({"key": key, "kind": "source"})
    record = {"total": len(DOCS) + len(SOURCE_QUOTES),
              "verified": len(DOCS) + len(SOURCE_QUOTES) - len(missing),
              "docs_total": len(DOCS), "source_total": len(SOURCE_QUOTES),
              "missing": missing, "quotes": quotes, "source_quotes": source_quotes}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(DOCS)}, source {len(SOURCE_QUOTES)}, missing {missing}")


if __name__ == "__main__":
    main()
