"""The host, the TLS library and the test certificates every measurement below starts from."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import ssl
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tlsharness as h  # noqa: E402

OUT = h.RESULTS / "01_host.json"


def openssl(*args: str) -> str:
    done = subprocess.run(["openssl", *args], capture_output=True, text=True)
    return done.stdout.strip()


def main() -> None:
    server_x509 = openssl("x509", "-in", str(h.CERTS / "server.pem"), "-noout", "-subject",
                          "-issuer", "-dates", "-serial", "-ext", "subjectAltName")
    server_text = openssl("x509", "-in", str(h.CERTS / "server.pem"), "-noout", "-text")
    sig_alg = next((line.split(":", 1)[1].strip() for line in server_text.splitlines()
                    if "Signature Algorithm" in line), "")
    key_line = next((line.strip() for line in server_text.splitlines()
                     if "Public-Key:" in line), "")
    ciphers_v = openssl("ciphers", "-v").splitlines()
    default_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    default_ciphers = [row["name"] for row in default_ctx.get_ciphers()]
    record = {
        "host": {
            "kernel": platform.release(),
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "cpus": os.cpu_count(),
            "openssl_bin": openssl("version").splitlines()[0],
            "ssl_module": ssl.OPENSSL_VERSION,
            "ssl_version_info": list(ssl.OPENSSL_VERSION_INFO),
            "has_tls13": ssl.HAS_TLSv1_3,
            "default_min_version": default_ctx.minimum_version.name,
            "default_max_version": default_ctx.maximum_version.name,
            "default_ciphers": default_ciphers,
            "default_cipher_count": len(default_ciphers),
            "ciphers_listed": len(ciphers_v),
            "ciphers_listed_tls12": sum(1 for line in ciphers_v if "TLSv1.2" in line),
            "alpn_supported": ssl.HAS_ALPN,
            "sni_supported": ssl.HAS_SNI,
            "openssl_default_ciphers": openssl("ciphers").split(":"),
        },
        "certificates": {
            "server_x509": server_x509.splitlines(),
            "signature_algorithm": sig_alg,
            "public_key": key_line,
            "ca_subject": openssl("x509", "-in", str(h.CERTS / "ca.pem"), "-noout", "-subject"),
            "client_subject": openssl("x509", "-in", str(h.CERTS / "client.pem"), "-noout",
                                      "-subject"),
            "other_ca_subject": openssl("x509", "-in", str(h.CERTS / "otherca.pem"), "-noout",
                                        "-subject"),
            "server_days": "30",
        },
        "transport": "TCP over loopback 127.0.0.1, a recording relay between client and server",
        "runs_per_cell": 5,
    }
    h.write_result("01_host.json", record)
    print(json.dumps({k: record[k] for k in ("host",)}, indent=1))
    print(server_x509)


if __name__ == "__main__":
    main()
