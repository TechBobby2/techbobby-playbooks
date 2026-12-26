import asyncio
from aiohttp import web, ClientSession

async def upload(request):
    return web.json_response({"bytes": len(await request.read())})

async def main():
    app = web.Application(client_max_size=2048)
    app.router.add_post("/upload", upload)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = runner.addresses[0][1]
    async with ClientSession() as session:
        async with session.post(f"http://127.0.0.1:{port}/upload", data=b"x" * 1500) as r:
            print(r.status, r.reason, await r.text())
    await runner.cleanup()

asyncio.run(main())
