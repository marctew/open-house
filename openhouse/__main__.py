"""Run the server: `python -m openhouse` (or the `openhouse` script)."""
from __future__ import annotations


def main() -> None:
    import uvicorn

    from . import config
    from .api.app import create_app

    s = config.load()
    app = create_app(s)

    class Server(uvicorn.Server):
        def handle_exit(self, sig, frame) -> None:
            # Streams and SSE never end by themselves: close them before uvicorn starts waiting on
            # them, and note what was playing so it resumes after the restart.
            ctx = app.state.ctx
            loop = ctx.events.loop
            if loop is not None:
                loop.call_soon_threadsafe(ctx.begin_shutdown)
            super().handle_exit(sig, frame)

    cfg = uvicorn.Config(app, host=s.host, port=s.port, proxy_headers=False,   # access.py needs the real peer
                         log_level="info", access_log=False, timeout_graceful_shutdown=5)
    Server(cfg).run()


if __name__ == "__main__":
    main()
