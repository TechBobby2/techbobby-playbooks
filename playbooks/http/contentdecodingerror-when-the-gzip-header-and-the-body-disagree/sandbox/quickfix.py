import zlib
def decode_strict(raw: bytes, header: str | None = None) -> bytes:
    for coding in reversed([c.strip().lower() for c in (header or "").split(",") if c.strip()]):
        if not raw or coding == "identity": continue  # an empty body passes through as b""
        if coding not in ("gzip", "x-gzip", "deflate"): raise ValueError(f"{coding}: unsupported encoding")
        z = zlib.decompressobj(16 + 15 if coding in ("gzip", "x-gzip") else 15)
        raw = z.decompress(raw) + z.flush()
        if not z.eof: raise ValueError(f"{coding}: stream cut before its end marker")
    return raw
