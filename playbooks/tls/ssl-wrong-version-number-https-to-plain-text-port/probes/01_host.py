"""Host, interpreter and TLS library facts for the WRONG_VERSION_NUMBER run.

    python3 probes/01_host.py    # writes results/01_host.json
"""
from __future__ import annotations

import json
import os
import platform
import ssl
import subprocess

from common import save


def version_of(module_name: str) -> str | None:
    try:
        module = __import__(module_name)
    except Exception:                                           # noqa: BLE001 - optional
        return None
    return getattr(module, "__version__", None)


def command_line(command: list[str]) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except Exception:                                           # noqa: BLE001
        return "absent"
    first = (done.stdout or done.stderr).strip().splitlines()
    return first[0] if first else "absent"


def main() -> None:
    context = ssl.create_default_context()
    ciphers = context.get_ciphers()
    host = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "openssl": ssl.OPENSSL_VERSION,
        "openssl_version_info": list(ssl.OPENSSL_VERSION_INFO),
        "libc": " ".join(platform.libc_ver()) if platform.libc_ver() else "glibc",
        "cpus": os.cpu_count(),
        "mem_total_kb": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1024,
        "uid": os.getuid(), "euid": os.geteuid(), "gid": os.getgid(),
        "pid": os.getpid(), "ppid": os.getppid(),
        "hostname": platform.node(),
        "ssl": {
            "has_tls13": ssl.HAS_TLSv1_3,
            "has_ssl2": bool(getattr(ssl, "HAS_SSLv2", False)),
            "has_ssl3": bool(getattr(ssl, "HAS_SSLv3", False)),
            "default_context_verify_mode": int(context.verify_mode),
            "default_context_check_hostname": context.check_hostname,
            "default_context_minimum": context.minimum_version.name,
            "default_context_maximum": context.maximum_version.name,
            "default_ciphers": len(ciphers),
            "protocol_tls_client": int(ssl.PROTOCOL_TLS_CLIENT),
            "verify_required": int(ssl.CERT_REQUIRED),
            "verify_none": int(ssl.CERT_NONE),
            "openssl_builtin_default_paths": bool(getattr(ssl, "get_default_verify_paths", None)),
        },
        "exceptions": {
            "sslerror_mro": " -> ".join(cls.__name__ for cls in ssl.SSLError.__mro__),
            "ssleoferror_mro": " -> ".join(cls.__name__ for cls in ssl.SSLEOFError.__mro__),
            "cert_error_mro": " -> ".join(cls.__name__ for cls in ssl.SSLCertVerificationError.__mro__),
            "ssleoferror_is_sslerror": issubclass(ssl.SSLEOFError, ssl.SSLError),
            "cert_is_sslerror": issubclass(ssl.SSLCertVerificationError, ssl.SSLError),
            "sslerror_is_oserror": issubclass(ssl.SSLError, OSError),
            "ssleoferror_reason_default": getattr(ssl.SSLEOFError, "reason", None),
        },
        "versions": {
            "requests": version_of("requests"),
            "httpx": version_of("httpx"),
            "urllib3": version_of("urllib3"),
            "cryptography": version_of("cryptography"),
            "aiohttp": version_of("aiohttp"),
            "curl_cli": command_line(["curl", "--version"]),
            "openssl_cli": command_line(["openssl", "version"]),
        },
        "tls_versions": {name: int(getattr(ssl.TLSVersion, name))
                         for name in ("MINIMUM_SUPPORTED", "TLSv1", "TLSv1_1", "TLSv1_2",
                                      "TLSv1_3", "MAXIMUM_SUPPORTED")},
    }
    # The error value of a real SSLError is the PY_SSL_ERROR enum value, not an OS errno.
    sample = ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)")
    host["exceptions"]["sample_errno"] = sample.errno
    host["exceptions"]["sample_strerror"] = str(sample)
    host["loopback"] = {"host": "127.0.0.1", "family": "AF_INET"}
    host["env_ssl_vars"] = sorted(name for name in os.environ
                                  if name.startswith("SSL") or name.startswith("REQUESTS")
                                  or name.startswith("CURL"))
    save("01_host.json", host)
    print(json.dumps({key: host[key] for key in
                      ("kernel", "python", "openssl", "uid", "cpus", "mem_total_kb")}, indent=1))
    print("ssl:", host["ssl"]["default_context_minimum"], host["ssl"]["default_context_maximum"],
          host["ssl"]["default_ciphers"], "ciphers")
    print("cli:", host["versions"]["curl_cli"], "|", host["versions"]["openssl_cli"])
    print("env:", host["env_ssl_vars"])


if __name__ == "__main__":
    main()
