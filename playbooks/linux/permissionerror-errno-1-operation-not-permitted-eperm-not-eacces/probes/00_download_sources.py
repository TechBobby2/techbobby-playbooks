"""Fetch the manual pages, the Docker seccomp page and the Linux 6.12 source files quoted.

    python3 probes/00_download_sources.py    # writes sources/ and sources/downloads.json
"""
from __future__ import annotations

import hashlib
import html
import json
import pathlib
import re
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
SRC = SOURCES / "src"
UA = {"User-Agent": "Mozilla/5.0 (compatible; techbobby-research)"}

DOCS = [
    ("caps7", "https://man7.org/linux/man-pages/man7/capabilities.7.html"),
    ("errno3", "https://man7.org/linux/man-pages/man3/errno.3.html"),
    ("seccomp2", "https://man7.org/linux/man-pages/man2/seccomp.2.html"),
    ("ptrace2", "https://man7.org/linux/man-pages/man2/ptrace.2.html"),
    ("chown2", "https://man7.org/linux/man-pages/man2/chown.2.html"),
    ("chmod2", "https://man7.org/linux/man-pages/man2/chmod.2.html"),
    ("kill2", "https://man7.org/linux/man-pages/man2/kill.2.html"),
    ("sched2", "https://man7.org/linux/man-pages/man2/sched_setscheduler.2.html"),
    ("prlimit2", "https://man7.org/linux/man-pages/man2/prlimit.2.html"),
    ("xattr7", "https://man7.org/linux/man-pages/man7/xattr.7.html"),
    ("raw7", "https://man7.org/linux/man-pages/man7/raw.7.html"),
    ("mknod2", "https://man7.org/linux/man-pages/man2/mknod.2.html"),
    ("chroot2", "https://man7.org/linux/man-pages/man2/chroot.2.html"),
    ("clock_settime2", "https://man7.org/linux/man-pages/man2/clock_settime.2.html"),
    ("sethostname2", "https://man7.org/linux/man-pages/man2/sethostname.2.html"),
    ("unshare2", "https://man7.org/linux/man-pages/man2/unshare.2.html"),
    ("userns7", "https://man7.org/linux/man-pages/man7/user_namespaces.7.html"),
    ("docker_seccomp", "https://docs.docker.com/engine/security/seccomp/"),
]

KERNEL = [
    "net/ipv4/af_inet.c", "kernel/sys.c", "fs/open.c", "fs/ioctl.c", "fs/xattr.c",
    "fs/attr.c", "kernel/ptrace.c", "kernel/time/time.c", "kernel/time/posix-timers.c",
    "kernel/fork.c", "kernel/module/main.c", "kernel/bpf/syscall.c", "fs/namespace.c",
    "kernel/printk/printk.c", "kernel/acct.c", "kernel/capability.c", "kernel/signal.c",
    "kernel/nsproxy.c", "kernel/user_namespace.c", "security/commoncap.c",
]


def html_text(source: str) -> str:
    source = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", source, flags=re.S | re.I)
    source = re.sub(r"</?(?:p|div|li|tr|td|th|h1|h2|h3|h4|h5|code|pre|br|dt|dd|section|article)"
                    r"[^>]*>", "\n", source, flags=re.I)
    source = re.sub(r"<[^>]+>", " ", source)
    text = html.unescape(source)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def fetch(name: str, url: str) -> dict:
    request = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(request, timeout=90) as response:
        status = response.status
        body = response.read()
    raw = SOURCES / f"{name}.html"
    raw.write_bytes(body)
    text_file = SOURCES / f"{name}.txt"
    text_file.write_text(html_text(body.decode("utf-8", "replace")), encoding="utf-8")
    return {"name": name, "url": url, "status": status, "bytes": len(body),
            "file": raw.name, "sha256": hashlib.sha256(body).hexdigest(),
            "text_file": text_file.name,
            "text_sha256": hashlib.sha256(text_file.read_bytes()).hexdigest(),
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}


def main() -> None:
    SOURCES.mkdir(exist_ok=True)
    SRC.mkdir(exist_ok=True)
    records = {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "docs": [], "sources": []}
    for name, url in DOCS:
        row = fetch(name, url)
        records["docs"].append(row)
        print(f"{row['status']} {row['bytes']:>8} bytes {name}")
    for relative in KERNEL:
        url = f"https://raw.githubusercontent.com/torvalds/linux/v6.12/{relative}"
        request = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(request, timeout=90) as response:
            body = response.read()
        target = SRC / relative.replace("/", "_")
        target.write_bytes(body)
        records["sources"].append({
            "kind": "linux-source", "release": "v6.12", "relative": relative, "url": url,
            "file": str(target.relative_to(SOURCES)),
            "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)})
        print(f"src {len(body):>8} bytes {relative}")
    (SOURCES / "downloads.json").write_text(json.dumps(records, indent=1) + "\n",
                                             encoding="utf-8")
    print(f"docs {len(records['docs'])}, sources {len(records['sources'])}")


if __name__ == "__main__":
    main()
