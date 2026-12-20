"""Record what this host and this curl build are."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import pathlib
import re
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "01_host.json"
MANUAL = HERE.parent / "sources" / "curl-manual.txt"


def main() -> None:
    version = subprocess.run(["curl", "-V"], capture_output=True, text=True).stdout.splitlines()[0]
    fields = version.split(" ")
    openssl = re.search(r"OpenSSL/([\d.]+)", version).group(1)
    record = {
        "curl_version": fields[1],
        "platform": fields[2].strip("()"),
        "libcurl": re.search(r"libcurl/([\d.]+)", version).group(1),
        "openssl": openssl,
        "features": [part for part in version.split(" ", 3)[-1].split(" ") if part
                     and "libcurl" not in part and "OpenSSL" not in part],
        "version_line": version,
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "cpus": os.cpu_count(),
        "manual_lines": len(MANUAL.read_text(encoding="utf-8").splitlines()),
        "manual_bytes": MANUAL.stat().st_size,
        "manual_sha256": hashlib.sha256(MANUAL.read_bytes()).hexdigest(),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("curl_version", "platform", "libcurl", "openssl", "python", "kernel",
                       "machine", "cpus", "manual_lines")}, indent=1))


if __name__ == "__main__":
    main()
