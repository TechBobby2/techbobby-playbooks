"""Host facts for the article 86 harness: interpreter, paths, site, venv, sys.flags."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import sysconfig

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "01_host.json"


def main() -> None:
    flags = {
        "no_site": bool(sys.flags.no_site),
        "isolated": bool(sys.flags.isolated),
        "safe_path": bool(sys.flags.safe_path),
        "ignore_environment": bool(sys.flags.ignore_environment),
        "dont_write_bytecode": bool(sys.flags.dont_write_bytecode),
    }
    payload = {
        "python": sys.version.split()[0],
        "implementation": sys.implementation.name,
        "kernel": os.uname().release,
        "machine": os.uname().machine,
        "libc": os.confstr("CS_GNU_LIBC_VERSION").split()[-1] if hasattr(os, "confstr") else None,
        "cpus": os.cpu_count(),
        "platform": sys.platform,
        "executable": sys.executable,
        "prefix": sys.prefix,
        "base_prefix": sys.base_prefix,
        "stdlib": sysconfig.get_path("stdlib"),
        "purelib": sysconfig.get_path("purelib"),
        "platlib": sysconfig.get_path("platlib"),
        "stdlib_zip": "/usr/local/lib/python312.zip",
        "stdlib_zip_exists": os.path.exists("/usr/local/lib/python312.zip"),
        "site_packages_entries": [p for p in sys.path if "site-packages" in p],
        "sys_path_default": sys.path,
        "pycache_tag": sys.implementation.cache_tag,
        "flags": flags,
        "env_pythonpath": os.environ.get("PYTHONPATH"),
        "env_pythonsafepath": os.environ.get("PYTHONSAFEPATH"),
        "env_dont_write_bytecode": os.environ.get("PYTHONDONTWRITEBYTECODE"),
        "pycache_prefix": sys.pycache_prefix,
        "dont_write_bytecode": sys.dont_write_bytecode,
        "venv_module": bool(subprocess.run([sys.executable, "-c", "import venv"],
                                           capture_output=True).returncode == 0),
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in
                      ("python", "kernel", "machine", "cpus", "prefix", "stdlib",
                       "site_packages_entries", "pycache_tag", "flags")}, indent=1))


if __name__ == "__main__":
    main()
