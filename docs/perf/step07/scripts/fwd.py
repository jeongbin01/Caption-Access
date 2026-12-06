"""TCP forwarder for the E2E: listens on :8001 inside this container, forwards to ca-pw:8001."""
import asyncio

async def pipe(r, w):
    try:
        while data := await r.read(65536):
            w.write(data); await w.drain()
    except Exception:
        pass
    finally:
        w.close()

async def handle(cr, cw):
    try:
        ur, uw = await asyncio.open_connection("ca-pw", 8001)
    except Exception:
        cw.close(); return
    await asyncio.gather(pipe(cr, uw), pipe(ur, cw))

async def main():
    srv = await asyncio.start_server(handle, "0.0.0.0", 8001)
    async with srv: await srv.serve_forever()

asyncio.run(main())
