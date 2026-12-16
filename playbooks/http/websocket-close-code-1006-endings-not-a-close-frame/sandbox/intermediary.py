"""A TCP intermediary that forwards bytes unchanged and cuts a connection that goes quiet.

It stands in for the reverse proxy in front of a WebSocket service: it does not speak
WebSocket, so when its idle timer expires it has no close frame to send and closes the socket.
That is the ending a ``proxy_read_timeout`` produces, and the reason a perfectly healthy client
can report 1006 while the origin has sent nothing.
"""
from __future__ import annotations

import asyncio
import socket
import struct


class Intermediary:
    def __init__(self, target: tuple[str, int], idle: float = 0.6, mode: str = "fin"):
        self.target = target
        self.idle = idle
        self.mode = mode
        self.port = 0
        self.cuts = 0
        self.bytes_forwarded = 0
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> "Intermediary":
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", self.port)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _handle(self, reader, writer):
        try:
            upstream_reader, upstream_writer = await asyncio.open_connection(*self.target)
        except OSError:
            writer.close()
            return
        last = [asyncio.get_running_loop().time()]

        async def pump(source, sink, count):
            try:
                while True:
                    chunk = await source.read(4096)
                    if not chunk:
                        return
                    count[0] += len(chunk)
                    last[0] = asyncio.get_running_loop().time()
                    sink.write(chunk)
                    await sink.drain()
            except (ConnectionError, asyncio.CancelledError):
                return

        counted = [0]
        pumps = [asyncio.create_task(pump(reader, upstream_writer, counted)),
                 asyncio.create_task(pump(upstream_reader, writer, counted))]
        try:
            while True:
                await asyncio.sleep(0.02)
                if all(task.done() for task in pumps):
                    writer.close()
                    upstream_writer.close()
                    return
                if asyncio.get_running_loop().time() - last[0] > self.idle:
                    self.cuts += 1
                    if self.mode == "reset":
                        sock = writer.get_extra_info("socket")
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                                        struct.pack("ii", 1, 0))
                        writer.transport.abort()
                        upstream_writer.transport.abort()
                    else:
                        writer.close()
                        upstream_writer.close()
                    return
        finally:
            self.bytes_forwarded += counted[0]
            for task in pumps:
                task.cancel()
