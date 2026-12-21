"""Print what contentcodec.diagnose says about five bodies of the same JSON payload."""
from __future__ import annotations

import json
import zlib

from contentcodec import diagnose, parse_encoding

payload = json.dumps({
    "service": "checkout",
    "event": "payment_authorized",
    "order": 84721,
    "currency": "USD",
    "amount": 129.00,
    "region": "eu-west-1",
    "trace": "a3f1c2d4e5b60718",
}, separators=(",", ":")).encode()


def gzip_bytes(data: bytes) -> bytes:
    compressor = zlib.compressobj(9, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    return compressor.compress(data) + compressor.flush()


gzip_stream = gzip_bytes(payload)
cases = [
    ("plain", "gzip", payload),
    ("valid", "gzip", gzip_stream),
    ("cut in half", "gzip", gzip_stream[: len(gzip_stream) // 2]),
    ("gzipped twice", "gzip", gzip_bytes(gzip_stream)),
    ("twice, declared", "gzip, gzip", gzip_bytes(gzip_stream)),
]
print(f"payload {len(payload)} bytes, gzip stream {len(gzip_stream)} bytes")
for name, header, body in cases:
    report = diagnose(header, body)
    print(f"{name:16} header={header:12} body={len(body):4} B -> {report['verdict']}")
print("parse_encoding('gzip, identity') =", parse_encoding("gzip, identity"))
