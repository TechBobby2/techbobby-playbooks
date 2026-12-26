"""Can a mode bit alone reproduce EACCES here? Scan for another uid's 0600 file first, then
open a file of our own with mode 0000 and mode 0644 five times each in a forked child.

    python3 probes/17_modebits.py    # writes results/17_modebits.json
"""
from __future__ import annotations

import os
import stat

from common import run_isolated, save

UID = os.getuid()
RUNS = 5
ROOTS = ("/etc", "/opt", "/tmp", "/dev/shm")
MAX_DEPTH = 4
PATH_ZERO = os.path.join("/tmp", "eperm94-mode-0000")
PATH_OPEN = os.path.join("/tmp", "eperm94-mode-0644")


def scan_other_uid() -> dict:
    rows = []
    for root in ROOTS:
        if not os.path.isdir(root):
            rows.append({"dir": root, "exists": False})
            continue
        files = other = zero = 0
        modes: dict[str, int] = {}
        for current, dirs, names in os.walk(root, followlinks=False):
            if current[len(root):].count(os.sep) >= MAX_DEPTH:
                dirs[:] = []
            for name in names:
                path = os.path.join(current, name)
                try:
                    info = os.lstat(path)
                except OSError:
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                files += 1
                if info.st_uid != UID:
                    other += 1
                    mode = oct(stat.S_IMODE(info.st_mode))
                    modes[mode] = modes.get(mode, 0) + 1
                    if stat.S_IMODE(info.st_mode) == 0o600:
                        zero += 1
        rows.append({"dir": root, "exists": True, "files": files, "other_uid_files": other,
                     "other_uid_0600": zero, "other_uid_modes": modes})
    return {"roots": rows,
            "other_uid_files": sum(row.get("other_uid_files", 0) for row in rows),
            "other_uid_0600": sum(row.get("other_uid_0600", 0) for row in rows),
            "modes": {mode: sum(row.get("other_uid_modes", {}).get(mode, 0) for row in rows)
                      for mode in sorted({m for row in rows
                                          for m in row.get("other_uid_modes", {})})}}


def own_file(mode: int) -> None:
    with open(PATH_OPEN if mode == 0o644 else PATH_ZERO, "wb") as handle:
        handle.write(b"eperm94")
    os.chmod(PATH_OPEN if mode == 0o644 else PATH_ZERO, mode)


def open_path(mode: int):
    path = PATH_OPEN if mode == 0o644 else PATH_ZERO

    def call() -> None:
        fd = os.open(path, os.O_RDONLY)
        os.close(fd)
    return call


def main() -> None:
    scan = scan_other_uid()
    for mode, path in ((0o000, PATH_ZERO), (0o644, PATH_OPEN)):
        own_file(mode)
        try:
            results = [run_isolated(open_path(mode)) for _ in range(RUNS)]
        finally:
            os.chmod(path, 0o600)
            os.unlink(path)
        ok = [row for row in results if row.get("ok")]
        first = results[0]
        signature = "ok" if first.get("ok") else f"{first.get('errno')}:{first.get('message')}"
        identical = len({("ok" if row.get("ok") else f"{row.get('errno')}:{row.get('message')}")
                         for row in results}) == 1
        scan[f"open_mode_{mode:04o}"] = {
            "path": path, "mode": oct(mode), "uid": UID, "runs": RUNS,
            "ok_runs": len(ok), "identical_runs": RUNS if identical else 1,
            "ok": len(ok) == RUNS, "errno": None if first.get("ok") else first.get("errno"),
            "errno_name": None if first.get("ok") else first.get("errno_name"),
            "class": None if first.get("ok") else first.get("class"),
            "message": None if first.get("ok") else first.get("message"),
            "signature": signature,
        }
    scan["measured"] = "yes"
    save("17_modebits.json", scan)
    print(json_summary(scan))


def json_summary(scan: dict) -> str:
    return (f"other-uid files {scan['other_uid_files']}, 0600 among them {scan['other_uid_0600']}, "
            f"modes {scan['modes']}; open 0000 -> {scan['open_mode_0000']['signature']} "
            f"({scan['open_mode_0000']['identical_runs']}/{RUNS}); open 0644 -> "
            f"{scan['open_mode_0644']['signature']} ({scan['open_mode_0644']['identical_runs']}/{RUNS})")


if __name__ == "__main__":
    main()
