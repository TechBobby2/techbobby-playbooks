"""WSGI app for the Gunicorn body-size probe.

It reads CONTENT_LENGTH bytes when the request declares a length, and otherwise reads
wsgi.input to EOF. Gunicorn 27.0.1 attaches a ChunkedReader for Transfer-Encoding: chunked
(gunicorn/http/message.py, set_body_reader), sets wsgi.input_terminated, so read() returns the
dechunked body; an app that only calls read(CONTENT_LENGTH) sees b"" for a chunked request.
"""
from __future__ import annotations

import json


def app(environ, start_response):
    stream = environ["wsgi.input"]
    declared = environ.get("CONTENT_LENGTH")
    if declared:
        data = stream.read(int(declared))
        read_mode = "content_length"
    else:
        data = stream.read()
        read_mode = "read_to_eof"
    body = json.dumps({"received": len(data),
                       "content_length": environ.get("CONTENT_LENGTH"),
                       "transfer_encoding": environ.get("HTTP_TRANSFER_ENCODING"),
                       "read_mode": read_mode,
                       "input_terminated": bool(environ.get("wsgi.input_terminated"))}).encode()
    start_response("200 OK", [("Content-Type", "application/json"),
                              ("Content-Length", str(len(body)))])
    return [body]
