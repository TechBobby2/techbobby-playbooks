"""Generate a throwaway self-signed EC certificate for the TLS experiments."""
from __future__ import annotations

import pathlib
import subprocess


def ensure_cert(directory) -> tuple[pathlib.Path, pathlib.Path]:
    base = pathlib.Path(directory)
    base.mkdir(parents=True, exist_ok=True)
    cert = base / "c.pem"
    key = base / "k.pem"
    if not (cert.exists() and key.exists()):
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
             "ec_paramgen_curve:P-256", "-keyout", str(key), "-out", str(cert),
             "-days", "30", "-nodes", "-subj", "/CN=localhost"],
            check=True, capture_output=True)
    return cert, key
