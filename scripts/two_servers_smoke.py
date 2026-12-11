# Smoke test: two uvicorn.Server instances in one loop, one signal stops both.
# Usage: .venv/bin/python scripts/two_servers_smoke.py 18780 18781   (set SELF_SIGNAL=1 to self-send SIGTERM)
# See docs/diagnosis/2026-12-10-uvicorn-two-servers.md
import asyncio, contextlib, os, signal, sys, threading, urllib.request
import uvicorn

async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while True:
            m = await receive()
            if m["type"] == "lifespan.startup": await send({"type": "lifespan.startup.complete"})
            else:
                await send({"type": "lifespan.shutdown.complete"}); return
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})

class Quiet(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):
        yield

def get(p):
    return urllib.request.urlopen(f"http://127.0.0.1:{p}/health", timeout=3).status

async def main(p1, p2):
    servers = [Quiet(uvicorn.Config(app, host="127.0.0.1", port=p, log_config=None, proxy_headers=False)) for p in (p1, p2)]
    loop = asyncio.get_running_loop()
    def stop():
        for s in servers: s.should_exit = True
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop)
    failed = []
    async def run_one(s):
        try:
            await s.serve()
        except SystemExit as e:   # uvicorn calls sys.exit(1) when bind fails
            failed.append(e.code); stop()
    tasks = [asyncio.ensure_future(run_one(s)) for s in servers]
    async def probe():
        for _ in range(50):
            if all(s.started for s in servers): break
            await asyncio.sleep(0.1)
        else:
            return
        print("health", await asyncio.to_thread(get, p1), await asyncio.to_thread(get, p2), flush=True)
        if os.environ.get("SELF_SIGNAL"): os.kill(os.getpid(), signal.SIGTERM)
    probe_t = asyncio.ensure_future(probe())
    await asyncio.gather(*tasks)
    probe_t.cancel()
    if failed:
        print("a server failed to start; others stopped; started:", [s.started for s in servers], flush=True)
        return 1
    print("clean exit; started:", [s.started for s in servers], flush=True)
    return 0

if __name__ == "__main__":
    sys.exit(asyncio.run(main(int(sys.argv[1]), int(sys.argv[2]))))
