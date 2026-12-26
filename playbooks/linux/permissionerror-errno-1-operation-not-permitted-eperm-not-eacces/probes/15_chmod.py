"""Can chmod by a non-owner reproduce EPERM here? Look for an existing file owned by another uid
on a writable filesystem, then call chmod with the file's own mode five times in a forked child.

    python3 probes/15_chmod.py    # writes results/15_chmod.json
"""
from __future__ import annotations

import os
import stat

from common import run_isolated, save

UID = os.getuid()
RUNS = 5
# World-writable tmpfs first, then the directories of the writable root tmpfs.
SCAN_ROOTS = ("/tmp", "/dev/shm", "/var/tmp", "/run", "/etc", "/opt")
MAX_DEPTH = 4


def mounts() -> list[tuple[str, str, str]]:
    """(mount point, fstype, options) from /proc/self/mounts, longest prefix wins."""
    rows = []
    with open("/proc/self/mounts", encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) >= 4:
                rows.append((parts[1], parts[2], parts[3]))
    rows.sort(key=lambda row: len(row[0]), reverse=True)
    return rows


def mount_of(path: str, table: list[tuple[str, str, str]]) -> dict:
    for point, fstype, options in table:
        if path == point or path.startswith(point.rstrip("/") + "/"):
            return {"mount": point, "fstype": fstype, "options": options}
    return {"mount": "", "fstype": "", "options": ""}


def scan(table: list[tuple[str, str, str]]) -> tuple[list[dict], list[dict]]:
    roots, candidates = [], []
    for root in SCAN_ROOTS:
        row = {"dir": root, "exists": os.path.isdir(root)}
        if not row["exists"]:
            roots.append(row)
            continue
        info = os.stat(root)
        row["world_writable"] = bool(info.st_mode & stat.S_IWOTH)
        row["writable_by_this_uid"] = os.access(root, os.W_OK)
        row["other_uid_files"] = 0
        row["files"] = 0
        for current, dirs, files in os.walk(root, followlinks=False):
            depth = current[len(root):].count(os.sep)
            if depth >= MAX_DEPTH:
                dirs[:] = []
            for name in files:
                path = os.path.join(current, name)
                try:
                    info = os.lstat(path)
                except OSError:
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                row["files"] += 1
                if info.st_uid != UID:
                    row["other_uid_files"] += 1
                    where = mount_of(path, table)
                    candidates.append({
                        "path": path, "uid": info.st_uid, "gid": info.st_gid,
                        "mode": oct(stat.S_IMODE(info.st_mode)), "size": info.st_size,
                        **where,
                    })
        roots.append(row)
    return roots, candidates


def main() -> None:
    table = mounts()
    roots, candidates = scan(table)
    chosen = None
    attempts = []
    for candidate in candidates:
        path = candidate["path"]
        mode = stat.S_IMODE(os.lstat(path).st_mode)
        before = oct(stat.S_IMODE(os.lstat(path).st_mode))
        results = [run_isolated(lambda path=path, mode=mode: os.chmod(path, mode))
                   for _ in range(RUNS)]
        after = oct(stat.S_IMODE(os.lstat(path).st_mode))
        errors = []
        for row in results:
            if row.get("ok"):
                errors.append("ok")
            else:
                errors.append(f"{row.get('errno_name')}:{row.get('class')}:{row.get('message')}")
        first = results[0]
        entry = {
            **candidate,
            "result": ("ok" if first.get("ok") else {
                "class": first.get("class"), "errno": first.get("errno"),
                "errno_name": first.get("errno_name"), "message": first.get("message"),
                "has_errno": first.get("has_errno")}),
            "runs": RUNS, "identical_runs": max(errors.count(signature) for signature in set(errors)),
            "mode_before": before, "mode_after": after, "mode_unchanged": before == after,
        }
        attempts.append(entry)
        if chosen is None and not first.get("ok") and first.get("errno_name") == "EPERM":
            chosen = entry
        print(f"{path}: uid {candidate['uid']} {candidate['mode']} -> {errors[0]} "
              f"({entry['identical_runs']}/{RUNS}), mode after {after}")

    resolv = run_isolated(lambda: os.chmod("/etc/resolv.conf", 0o640))
    resolv_row = None
    if os.path.exists("/etc/resolv.conf"):
        info = os.lstat("/etc/resolv.conf")
        resolv_row = {
            "path": "/etc/resolv.conf", "uid": info.st_uid,
            "mode": oct(stat.S_IMODE(info.st_mode)), "size": info.st_size,
            **mount_of("/etc/resolv.conf", table),
            "ok": resolv.get("ok"), "errno": resolv.get("errno"),
            "errno_name": resolv.get("errno_name"), "message": resolv.get("message"),
        }

    payload = {
        "uid": UID, "runs": RUNS,
        "roots": roots,
        "candidates": candidates,
        "attempts": attempts,
        "measured": "yes" if chosen else "no",
        "reason": (None if chosen else
                   "no existing file owned by another uid was found on a writable filesystem"),
        "chosen": ({"path": chosen["path"], "uid": chosen["uid"], "gid": chosen["gid"],
                    "mode": chosen["mode"], "size": chosen["size"], "mount": chosen["mount"],
                    "fstype": chosen["fstype"], "options": chosen["options"],
                    "errno": chosen["result"]["errno"], "errno_name": chosen["result"]["errno_name"],
                    "class": chosen["result"]["class"], "message": chosen["result"]["message"],
                    "identical_runs": chosen["identical_runs"], "runs": chosen["runs"],
                    "mode_unchanged": chosen["mode_unchanged"]} if chosen else None),
        "resolv_conf": resolv_row,
    }
    save("15_chmod.json", payload)
    print("measured:", payload["measured"])
    if resolv_row:
        print(f"/etc/resolv.conf ({resolv_row['mount']} {resolv_row['options'].split(',')[0]}): "
              f"{resolv_row['errno_name']} {resolv_row['errno']}")


if __name__ == "__main__":
    main()
