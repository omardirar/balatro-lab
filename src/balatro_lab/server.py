"""One supervised ASGI process. Only the dashboard router is served on the Unix socket."""

import asyncio
import contextlib
import os
import signal
import socket
import sys

import uvicorn

from .netguard import constrain
from .store import ROOT


class Server(uvicorn.Server):
    def capture_signals(self):
        # SIGTERM belongs to the service, including both listener instances.
        return contextlib.nullcontext()


def instance(app, *, limit=64):
    return Server(
        uvicorn.Config(
            app,
            loop="asyncio",
            http="h11",
            ws="none",
            proxy_headers=False,
            access_log=False,
            server_header=False,
            limit_concurrency=limit,
            timeout_keep_alive=5,
            timeout_graceful_shutdown=8,
            h11_max_incomplete_event_size=16384,
        )
    )


def stop_event():
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    return stop


async def serve():
    from backend.app import app, console

    stop = stop_event()
    listeners = [socket.socket(fileno=i) for i in (3, 4)]
    local = next(s for s in listeners if s.family == socket.AF_INET)
    private = next(s for s in listeners if s.family == socket.AF_UNIX)
    if local.getsockname() != ("127.0.0.1", 8765) or not private.getsockname().endswith(
        "/balatro-lab/console.sock"
    ):
        raise RuntimeError("Unexpected service sockets")
    services = [instance(app), instance(console)]
    tasks = [
        asyncio.create_task(server.serve(sockets=[listener]))
        for server, listener in zip(services, [local, private], strict=True)
    ]
    stopper = asyncio.create_task(stop.wait())
    await asyncio.wait([*tasks, stopper], return_when=asyncio.FIRST_COMPLETED)
    for server in services:
        server.should_exit = True
    await asyncio.gather(*tasks)
    if not stopper.done():
        raise RuntimeError("A listener stopped unexpectedly")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    constrain(unix=os.environ["LAB_INFERENCE_SOCKET"])
    asyncio.run(serve())
