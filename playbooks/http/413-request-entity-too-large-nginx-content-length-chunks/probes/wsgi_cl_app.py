"""WSGI app that reads only CONTENT_LENGTH bytes (the old test app).

For a chunked request with no CONTENT_LENGTH header it reads 0 bytes and answers 200 with
received 0, even though Gunicorn 27.0.1 dechunks the body behind the ChunkedReader.
"""
from __future__ import annotations

import json


def app(environ, start_response):
    stream = environ["wsgi.input"]
    declared = environ.get("CONTENT_LENGTH")
    data = stream.read(int(declared)) if declared else stream.read(0)
    body = json.dumps({"received": len(data),
                       "content_length": declared,
                       "transfer_encoding": environ.get("HTTP_TRANSFER_ENCODING"),
                       "read_mode": "content_length_only"}).encode()
    start_response("200 OK", [("Content-Type", "application/json"),
                              ("Content-Length", str(len(body)))])
    return [body]
