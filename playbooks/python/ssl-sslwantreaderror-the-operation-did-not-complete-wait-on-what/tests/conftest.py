from __future__ import annotations

import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sandbox"))
os.environ.setdefault("TLS_CERT", str(ROOT / "cert" / "c.pem"))
os.environ.setdefault("TLS_KEY", str(ROOT / "cert" / "k.pem"))

# The live tests wrap a loopback socket with a throwaway self-signed certificate. When
# cert/ is absent (a fresh checkout), probes/mkcert.py generates one with the openssl
# binary; the pair is test-only and never leaves the temporary loopback connection.
from mkcert import ensure_cert  # noqa: E402

ensure_cert(ROOT / "cert")
