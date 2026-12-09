"""Run the server: `python -m openhouse` (or the `openhouse` script)."""
from __future__ import annotations


def main() -> None:
    import uvicorn

    from . import config
    from .api.app import create_app

    s = config.load()
    uvicorn.run(create_app(s), host=s.host, port=s.port, proxy_headers=True, forwarded_allow_ips="*",
                log_level="info", access_log=False,
                timeout_graceful_shutdown=3)   # streams and SSE never close by themselves


if __name__ == "__main__":
    main()
