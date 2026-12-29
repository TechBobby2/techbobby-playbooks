"""The fifteen ENOENT fixtures, one per case, driven in a fresh child process.

    python3 enoent_cases.py <case_name>

Each case is run in a fresh temporary directory as the child's working directory. The
driver prints one JSON object: the exception class, errno, filename, whether that name
exists or is a link (lexists), the case's extra facts and the verdict diagnose() gives.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import enoent  # noqa: E402

BROKEN_LOADER = "/lib64/xd-linux-x86-64.so.2"
REAL_LOADER = "/lib64/ld-linux-x86-64.so.2"
NFC_NAME = "\ud55c\uae00.txt"                 # 한글.txt in NFC
NFD_NAME = unicodedata.normalize("NFD", NFC_NAME)


def _script(path: pathlib.Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _build_loader_binary(target: pathlib.Path) -> bool:
    source = pathlib.Path("/bin/true")
    if not source.exists():
        return False
    raw = source.read_bytes()
    if REAL_LOADER.encode() not in raw:
        return False
    target.write_bytes(raw.replace(REAL_LOADER.encode(), BROKEN_LOADER.encode()))
    target.chmod(0o755)
    return True


def case_missing_file() -> dict:
    return {"trigger": lambda: open("missing.txt"), "diag": {"call": "open"}, "extra": {}}


def case_missing_parent() -> dict:
    return {"trigger": lambda: open("out/a.txt", "w"), "diag": {"call": "open"},
            "extra": {"parent": "out"}}


def case_broken_symlink() -> dict:
    os.symlink("target-nope", "link.txt")
    return {"trigger": lambda: open("link.txt"), "diag": {"call": "open"},
            "extra": {"link_target": os.readlink("link.txt")}}


def case_tilde_path() -> dict:
    return {"trigger": lambda: open("~/data.txt"), "diag": {"call": "open"}, "extra": {}}


def case_trailing_newline() -> dict:
    pathlib.Path("data.txt").write_text("payload\n", encoding="utf-8")
    return {"trigger": lambda: open("data.txt\n"), "diag": {"call": "open"},
            "extra": {"stripped_exists": os.path.exists("data.txt")}}


def case_nfd_filename() -> dict:
    pathlib.Path(NFC_NAME).write_text("payload\n", encoding="utf-8")
    return {"trigger": lambda: open(NFD_NAME), "diag": {"call": "open"},
            "extra": {"nfc_exists": os.path.exists(NFC_NAME),
                      "nfc_bytes": len(NFC_NAME.encode()), "nfd_bytes": len(NFD_NAME.encode())}}


def case_other_cwd() -> dict:
    project = pathlib.Path("project")
    project.mkdir()
    (project / "data.txt").write_text("from the script folder\n", encoding="utf-8")
    (project / "read.py").write_text(
        'print(open("data.txt").read(), end="")\n', encoding="utf-8")
    return {"trigger": lambda: open("data.txt"),
            "diag": {"call": "open", "script": "project/read.py"},
            "extra": {"script_relative_exists": os.path.exists("project/data.txt")}}


def case_argv_string() -> dict:
    return {"trigger": lambda: subprocess.run("ls -l"), "diag": {"call": "subprocess"},
            "extra": {"first_token": "ls", "shell": False}}


def case_missing_cwd() -> dict:
    return {"trigger": lambda: subprocess.run(["/bin/true"], cwd="nodir"),
            "diag": {"call": "subprocess", "cwd": "nodir"}, "extra": {"cwd": "nodir"}}


def case_missing_interpreter() -> dict:
    _script(pathlib.Path("s1.sh"), "#!/no/such/python3\necho hi\n")
    return {"trigger": lambda: subprocess.run(["./s1.sh"]), "diag": {"call": "subprocess"},
            "extra": {"interpreter": "/no/such/python3"}}


def case_crlf_shebang() -> dict:
    path = pathlib.Path("crlf.sh")
    path.write_bytes(b"#!/bin/sh\r\necho hi\n")
    path.chmod(0o755)
    return {"trigger": lambda: subprocess.run(["./crlf.sh"]), "diag": {"call": "subprocess"},
            "extra": {"interpreter_as_read": "/bin/sh\r"}}


def case_missing_loader() -> dict:
    built = _build_loader_binary(pathlib.Path("patched"))
    if not built:
        raise RuntimeError("/bin/true with the expected loader was not found")
    return {"trigger": lambda: subprocess.run(["./patched"]), "diag": {"call": "subprocess"},
            "extra": {"loader": BROKEN_LOADER, "original_loader": REAL_LOADER}}


def case_empty_path() -> dict:
    return {"trigger": lambda: open(""), "diag": {"call": "open"}, "extra": {}}


def case_deleted_cwd() -> dict:
    def trigger() -> None:
        os.mkdir("gone")
        absolute = os.path.abspath("gone")
        os.chdir("gone")
        os.rmdir(absolute)
        os.getcwd()
    return {"trigger": trigger, "diag": {"call": "getcwd"}, "extra": {"removed": "gone"}}


def case_enotdir_control() -> dict:
    pathlib.Path("data.txt").write_text("payload\n", encoding="utf-8")
    return {"trigger": lambda: open("data.txt/x"), "diag": {"call": "open"},
            "extra": {"component": "data.txt"}}


CASES = {
    "missing_file": case_missing_file,
    "missing_parent": case_missing_parent,
    "broken_symlink": case_broken_symlink,
    "tilde_path": case_tilde_path,
    "trailing_newline": case_trailing_newline,
    "nfd_filename": case_nfd_filename,
    "other_cwd": case_other_cwd,
    "argv_string": case_argv_string,
    "missing_cwd": case_missing_cwd,
    "missing_interpreter": case_missing_interpreter,
    "crlf_shebang": case_crlf_shebang,
    "missing_loader": case_missing_loader,
    "empty_path": case_empty_path,
    "deleted_cwd": case_deleted_cwd,
    "enotdir_control": case_enotdir_control,
}

ORDER = list(CASES)


def run_case(name: str) -> dict:
    spec = CASES[name]()
    result: dict = {"case": name, "extra": spec.get("extra", {})}
    try:
        spec["trigger"]()
        result.update({"raised": False})
    except OSError as exc:
        filename = exc.filename
        result.update({
            "raised": True, "exc": type(exc).__name__, "errno": exc.errno,
            "filename": filename, "strerror": exc.strerror, "message": str(exc),
            "lexists": None if filename is None else os.path.lexists(filename),
            "exists": None if filename is None else os.path.exists(filename),
        })
    if result.get("raised"):
        verdict = enoent.diagnose(result["errno"], result.get("filename"), **spec["diag"])
        result["diag"] = verdict
        result["kind"] = verdict["kind"]
    return result


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        print("usage: enoent_cases.py <" + "|".join(CASES) + ">", file=sys.stderr)
        return 2
    print(json.dumps(run_case(sys.argv[1]), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
