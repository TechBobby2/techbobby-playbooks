"""aiohttp server used by the aiohttp probes.

    python3 probes/aiohttp_app.py PORT MAX_SIZE read|noread|iter_chunked|readany|content_read|post|multipart_part|multipart_chunk
"""
from __future__ import annotations

import sys

from aiohttp import web


def make_app(max_size: int, mode: str) -> web.Application:
    async def health(_request):
        return web.json_response({"ok": True})

    if mode == "read":
        async def handler(request):
            body = await request.read()
            return web.json_response({"received": len(body),
                                      "content_length": request.headers.get("Content-Length"),
                                      "transfer_encoding": request.headers.get("Transfer-Encoding")})
    elif mode == "iter_chunked":
        async def handler(request):
            total = 0
            async for chunk in request.content.iter_chunked(65536):
                total += len(chunk)
            return web.json_response({"received": total, "mode": mode,
                                      "content_length": request.headers.get("Content-Length"),
                                      "transfer_encoding": request.headers.get("Transfer-Encoding")})
    elif mode == "readany":
        async def handler(request):
            total = 0
            while True:
                chunk = await request.content.readany()
                if not chunk:
                    break
                total += len(chunk)
            return web.json_response({"received": total, "mode": mode,
                                      "content_length": request.headers.get("Content-Length"),
                                      "transfer_encoding": request.headers.get("Transfer-Encoding")})
    elif mode == "content_read":
        async def handler(request):
            data = await request.content.read()
            return web.json_response({"received": len(data), "mode": mode,
                                      "content_length": request.headers.get("Content-Length"),
                                      "transfer_encoding": request.headers.get("Transfer-Encoding")})
    elif mode == "post":
        async def handler(request):
            form = await request.post()
            received = 0
            for value in form.values():
                if isinstance(value, web.FileField):
                    received += len(value.file.read())
                    value.file.seek(0)
                else:
                    received += len(value)
            return web.json_response({"received": received, "fields": len(form),
                                      "mode": mode,
                                      "content_type": request.content_type,
                                      "content_length": request.headers.get("Content-Length")})
    elif mode == "multipart_part":
        async def handler(request):
            reader = await request.multipart()
            parts = 0
            received = 0
            while True:
                part = await reader.next()
                if part is None:
                    break
                data = await part.read()
                received += len(data)
                parts += 1
            return web.json_response({"received": received, "parts": parts, "mode": mode,
                                      "content_length": request.headers.get("Content-Length")})
    elif mode == "multipart_chunk":
        async def handler(request):
            reader = await request.multipart()
            parts = 0
            received = 0
            while True:
                part = await reader.next()
                if part is None:
                    break
                parts += 1
                while True:
                    chunk = await part.read_chunk(65536)
                    if not chunk:
                        break
                    received += len(chunk)
            return web.json_response({"received": received, "parts": parts, "mode": mode,
                                      "content_length": request.headers.get("Content-Length")})
    else:
        async def handler(request):
            return web.json_response({"noread": True,
                                      "content_length": request.headers.get("Content-Length")})

    app = web.Application(client_max_size=max_size)
    app.router.add_get("/health", health)
    app.router.add_post("/upload", handler)
    return app


def main() -> None:
    port = int(sys.argv[1])
    max_size = int(sys.argv[2])
    mode = sys.argv[3] if len(sys.argv) > 3 else "read"
    web.run_app(make_app(max_size, mode), host="127.0.0.1", port=port, print=None)


if __name__ == "__main__":
    main()
