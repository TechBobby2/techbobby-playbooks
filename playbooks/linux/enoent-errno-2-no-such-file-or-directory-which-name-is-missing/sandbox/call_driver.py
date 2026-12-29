"""One trigger per child process with a PEP 578 audit hook recording the call argument.

    python3 call_driver.py <trigger_name>
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

REAL_LOADER = "/lib64/ld-linux-x86-64.so.2"
BROKEN_LOADER = "/lib64/xd-linux-x86-64.so.2"
AUDITED = ("open", "os.chdir", "os.exec", "subprocess.Popen")


def _script(path: pathlib.Path, data: bytes) -> None:
    path.write_bytes(data)
    path.chmod(0o755)


def _loader_copy(path: pathlib.Path) -> bool:
    source = pathlib.Path("/bin/true")
    if not source.exists():
        return False
    raw = source.read_bytes()
    if REAL_LOADER.encode() not in raw:
        return False
    path.write_bytes(raw.replace(REAL_LOADER.encode(), BROKEN_LOADER.encode()))
    path.chmod(0o755)
    return True


def _prep_open_missing() -> tuple:
    return (lambda: open("missing.txt")), "open", "path", "missing.txt"


def _prep_open_broken() -> tuple:
    os.symlink("target-nope", "link.txt")
    return (lambda: open("link.txt")), "open", "path", "target-nope"


def _prep_chdir() -> tuple:
    return (lambda: os.chdir("nodir")), "os.chdir", "path", "nodir"


def _prep_subprocess_cwd() -> tuple:
    return (lambda: subprocess.run(["/bin/true"], cwd="nodir")), "subprocess.Popen", "cwd", "nodir"


def _prep_subprocess_string() -> tuple:
    return (lambda: subprocess.run("ls -l")), "subprocess.Popen", "path", "ls -l on PATH"


def _prep_subprocess_shebang() -> tuple:
    _script(pathlib.Path("s1.sh"), b"#!/no/such/python3\necho hi\n")
    return (lambda: subprocess.run(["./s1.sh"])), "subprocess.Popen", "path", "/no/such/python3"


def _prep_subprocess_crlf() -> tuple:
    _script(pathlib.Path("crlf.sh"), b"#!/bin/sh\r\necho hi\n")
    return (lambda: subprocess.run(["./crlf.sh"])), "subprocess.Popen", "path", "/bin/sh\\r"


def _prep_subprocess_loader() -> tuple:
    if not _loader_copy(pathlib.Path("patched")):
        raise RuntimeError("no /bin/true with the expected loader")
    return (lambda: subprocess.run(["./patched"])), "subprocess.Popen", "path", BROKEN_LOADER


def _prep_execve_shebang() -> tuple:
    _script(pathlib.Path("s1.sh"), b"#!/no/such/python3\necho hi\n")
    return (lambda: os.execve("./s1.sh", ["./s1.sh"], {})), "os.exec", "path", "/no/such/python3"


def _prep_execv_shebang() -> tuple:
    _script(pathlib.Path("s1.sh"), b"#!/no/such/python3\necho hi\n")
    return (lambda: os.execv("./s1.sh", ["./s1.sh"])), "os.exec", "path", "/no/such/python3"


def _prep_getcwd_deleted() -> tuple:
    def trigger() -> None:
        os.mkdir("gone")
        absolute = os.path.abspath("gone")
        os.chdir("gone")
        os.rmdir(absolute)
        os.getcwd()
    return trigger, "", "", "the deleted working directory"


TRIGGERS = {
    "open_missing": _prep_open_missing,
    "open_broken_link": _prep_open_broken,
    "chdir_missing": _prep_chdir,
    "subprocess_cwd_missing": _prep_subprocess_cwd,
    "subprocess_string": _prep_subprocess_string,
    "subprocess_shebang": _prep_subprocess_shebang,
    "subprocess_crlf": _prep_subprocess_crlf,
    "subprocess_loader": _prep_subprocess_loader,
    "execve_shebang": _prep_execve_shebang,
    "execv_shebang": _prep_execv_shebang,
    "getcwd_deleted": _prep_getcwd_deleted,
}

ORDER = list(TRIGGERS)


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in TRIGGERS:
        print("usage: call_driver.py <" + "|".join(TRIGGERS) + ">", file=sys.stderr)
        return 2
    name = sys.argv[1]
    trigger, event, source, really_missing = TRIGGERS[name]()
    events: list[dict] = []

    def hook(evt: str, args: tuple) -> None:
        if evt in AUDITED:
            shown = []
            for value in args[:4]:
                shown.append(value if value is None or isinstance(value, (str, int, list)) else str(value))
            events.append({"event": evt, "args": shown})

    sys.addaudithook(hook)
    record: dict = {"trigger": name, "event": event, "arg_source": source,
                    "really_missing": really_missing, "raised": False}
    try:
        trigger()
    except OSError as exc:
        filename = exc.filename
        record.update({
            "raised": True, "exc": type(exc).__name__, "errno": exc.errno,
            "filename": filename, "filename_repr": "None" if filename is None else repr(filename),
            "message": str(exc),
            "lexists": None if filename is None else os.path.lexists(filename),
        })
    record["events"] = events
    first_event = next((row for row in events if row["event"] == event), None)
    if first_event is None:
        record["event_arg"] = None
    elif source == "cwd":
        record["event_arg"] = first_event["args"][2] if len(first_event["args"]) > 2 else None
    else:
        record["event_arg"] = first_event["args"][0] if first_event["args"] else None
    record["same_as_filename"] = (record.get("event_arg") == record.get("filename")
                                  and record.get("filename") is not None)
    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
