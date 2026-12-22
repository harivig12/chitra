# uvicorn 0.54.0: two servers in one event loop

Checked against the installed `uvicorn==0.54.0` (`.venv`) on Python 3.12.  The behaviour is covered by `tests/test_two_servers.py`.
(ports 18780/18781 and 18790-18793 used for the test; the live container was not touched).

## Signal hook (design assumption confirmed, with one change)

- `Server.serve()` is `with self.capture_signals(): await self._serve(sockets)` (`uvicorn/server.py`).
- **The hook in 0.54.0 is `Server.capture_signals`**, a `@contextlib.contextmanager` (not `install_signal_handlers`; that
  name no longer exists). It calls `signal.signal(sig, self.handle_exit)` for `HANDLED_SIGNALS` (SIGINT, SIGTERM), restores
  the old handlers on exit, then re-raises any captured signals with `signal.raise_signal`.
- Two servers would each overwrite the other's handlers, so only the last one would be stopped by a signal.
- `handle_exit` sets `should_exit = True`; a second SIGINT while `should_exit` is set sets `force_exit`.

## Code that worked

```python
class Quiet(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):      # no-op: we install the handlers ourselves
        yield

servers = [Quiet(uvicorn.Config(app, host=..., port=p, log_config=None, proxy_headers=False)) for p in ports]
loop = asyncio.get_running_loop()
def stop():
    for s in servers: s.should_exit = True
for sig in (signal.SIGINT, signal.SIGTERM):
    loop.add_signal_handler(sig, stop)

failed = []
async def run_one(s):
    try:
        await s.serve()
    except SystemExit as e:        # bind failure
        failed.append(e.code); stop()
await asyncio.gather(*(run_one(s) for s in servers))
return 1 if failed else 0           # sys.exit(asyncio.run(main()))
```

## Results

| Case | Result |
| --- | --- |
| Both servers started, `GET /health` on each | 200 and 200 |
| One SIGTERM (self-sent, and `kill -TERM` from outside) | both stop, "clean exit", exit code 0 |
| One SIGINT (`kill -INT`) | both stop, exit code 0 |
| Admin port already taken (second server) | first server started, then stopped by `stop()`; exit code 1 |
| Frame port already taken (first server) | second server started, then stopped by `stop()`; exit code 1 |

## Differences and gotchas

- **Bind failure raises `SystemExit(1)` out of `serve()`**, it does not raise `OSError` (uvicorn logs
  `[Errno 98] error while attempting to bind ...` and calls `sys.exit(1)`). Left alone inside `asyncio.gather`, the
  `SystemExit` escapes the event loop with a noisy traceback and the other server is not stopped cleanly. Catch it
  per server in a wrapper (`run_one` above), call `stop()`, and return a non-zero exit code after the gather.
- A bind failure is caught after the other server may already be serving, so the other server does run briefly.
- With the no-op `capture_signals`, uvicorn no longer re-raises the signal after shutdown, so the process exits
  normally with 0 (a plain `kill -TERM` gives 0, not 143). Docker treats both as a clean stop.
- Use `loop.add_signal_handler` (Unix, main thread). The container is Linux, so this is fine.
- Not tested: a second SIGINT forcing exit (`force_exit` is not set by our `stop()`; add it if wanted).
