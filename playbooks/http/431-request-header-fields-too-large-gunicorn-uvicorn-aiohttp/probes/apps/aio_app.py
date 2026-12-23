import asyncio
import json
import sys

from aiohttp import web


async def ok(request):
    return web.Response(text="ok\n")


app = web.Application()
app.router.add_route("GET", "/{tail:.*}", ok)

if __name__ == "__main__":
    port = int(sys.argv[1])
    kwargs = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    runner = web.AppRunner(app, **kwargs)

    async def main():
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", port)
        await site.start()
        await asyncio.Event().wait()

    asyncio.run(main())
