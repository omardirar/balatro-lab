"""Native home LAN ingress. No ledger, Ollama, catalogue or arbitrary upstream URLs."""

import asyncio
import configparser
import fcntl
import ipaddress
import os
import re
import socket
import struct
import tomllib
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .httpguard import ASSETS, error, protected, validate
from .netguard import constrain
from .server import instance, stop_event
from .store import ROOT

DNS = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
DEVICES = Path("/run/NetworkManager/devices")


def profile(interface):
    try:
        index = socket.if_nametoindex(interface)
        device = configparser.ConfigParser(interpolation=None, strict=False)
        device.read(DEVICES / str(index))
        return str(UUID(device.get("device", "connection-uuid")))
    except (OSError, ValueError, configparser.Error):
        return None


class Network(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    interface: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,15}$")
    connection: str
    network: str
    bind: str
    port: int = Field(ge=1024, le=65535)
    connector: str
    public_host: str = ""

    @property
    def subnet(self):
        return ipaddress.IPv4Network(self.network)

    def inside(self, address):
        try:
            ip = ipaddress.IPv4Address(address)
        except ValueError:
            return False
        return ip in self.subnet and ip not in (
            self.subnet.network_address,
            self.subnet.broadcast_address,
        )

    @model_validator(mode="after")
    def check(self):
        if str(UUID(self.connection)) != self.connection:
            raise ValueError("Expected a NetworkManager UUID")
        if self.subnet.prefixlen < 24 or not any(
            self.subnet.subnet_of(ipaddress.IPv4Network(n))
            for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        ):
            raise ValueError("Expected a private home subnet, /24 or smaller")
        if (
            self.interface == "lo"
            or not self.inside(self.connector)
            or (self.bind != "auto" and not self.inside(self.bind))
        ):
            raise ValueError("Invalid home network")
        if self.port in (11434, 8000, 5173) or (
            self.public_host and not DNS.fullmatch(self.public_host)
        ):
            raise ValueError("Invalid dashboard target")
        return self

    def address(self):
        if profile(self.interface) != self.connection:
            return None
        # Linux SIOCGIFADDR reads the primary IPv4 address of this interface.
        req = struct.pack("256s", self.interface.encode())
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                address = socket.inet_ntoa(fcntl.ioctl(probe, 0x8915, req)[20:24])
                mask = socket.inet_ntoa(fcntl.ioctl(probe, 0x891B, req)[20:24])
        except OSError:
            return None
        if (
            self.inside(address)
            and self.bind in ("auto", address)
            and mask == str(self.subnet.netmask)
        ):
            return address
        return None

    def origin(self, peer, host, address):
        if not self.inside(peer) or not self.inside(address):
            return None
        if host == f"{address}:{self.port}":
            return "http://" + host
        if (
            peer == self.connector
            and DNS.fullmatch(host)
            and (not self.public_host or host == self.public_host)
        ):
            return "https://" + host
        return None


def application(cfg, address, transport, verify_address=True):
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(
            base_url="http://lab",
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            timeout=10,
        ) as client:
            app.state.client = client
            yield

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if verify_address and cfg.address() != address:
            return error(503, "Home interface unavailable")
        peer = request.client.host if request.client else ""
        origin = cfg.origin(peer, request.headers.get("host", "").lower(), address)
        if not origin:
            return error(403, "Host or network denied")
        try:
            denial = await asyncio.wait_for(validate(request, origin), timeout=5)
        except TimeoutError:
            return error(408, "Request timed out")
        if denial is not None:
            return denial
        return protected(await call_next(request))

    @app.api_route("/{route:path}", methods=["GET", "HEAD", "POST"])
    async def proxy(route: str, request: Request):
        path = "/" + route
        if path in ("/", "/lab"):
            return RedirectResponse("/lab/")
        if ASSETS.fullmatch(path):
            file = ROOT / "apps/dashboard/dist" / (path[5:] or "index.html")
            if not file.is_file() or file.is_symlink():
                return error(404, "Missing asset")
            return FileResponse(file)
        # Reconstruct from a fixed origin and a canonical allowlisted path. No cookies,
        # auth headers, proxy metadata or caller-selected destinations cross the socket.
        url = httpx.URL("http://lab" + path).copy_with(
            query=request.scope["query_string"]
        )
        headers = {"accept-encoding": "identity"}
        streaming = path == "/api/lab/stream" and request.method == "GET"
        if streaming and "last-event-id" in request.headers:
            headers["last-event-id"] = request.headers["last-event-id"]
        body = None
        if request.method == "POST":
            body = await request.body()
            headers.update(
                {"content-type": "application/json", "x-lab-action": "confirm"}
            )
        try:
            outbound = app.state.client.build_request(
                request.method,
                url,
                content=body,
                headers=headers,
                timeout=35
                if streaming
                else 190
                if path == "/api/lab/conversation"
                else 12,
            )
            outbound.headers.pop("cookie", None)
            result = await app.state.client.send(
                outbound, follow_redirects=False, stream=streaming
            )
        except httpx.HTTPError:
            return error(503, "Dashboard API unavailable")
        if streaming:
            if result.status_code == 200 and result.headers.get(
                "content-type", ""
            ).startswith("text/event-stream"):

                async def chunks():
                    try:
                        async for chunk in result.aiter_bytes():
                            yield chunk
                    finally:
                        await result.aclose()

                return StreamingResponse(
                    chunks(),
                    media_type="text/event-stream",
                    headers={"X-Accel-Buffering": "no"},
                )
            await result.aread()
            await result.aclose()
        if (
            not result.headers.get("content-type", "").startswith("application/json")
            or result.is_redirect
        ):
            return error(502, "Unexpected upstream response")
        return Response(
            result.content,
            status_code=result.status_code,
            media_type="application/json",
        )

    return app


async def serve(cfg, upstream):
    stop = stop_event()
    last = None
    while not stop.is_set():
        if DEVICES.stat().st_nlink == 0:
            raise RuntimeError("NetworkManager restarted")
        address = cfg.address()
        if address is None:
            if last != "waiting":
                print("Waiting for the configured home network", flush=True)
            last = "waiting"
            await asyncio.sleep(2)
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_BINDTODEVICE,
                cfg.interface.encode() + b"\0",
            )
            listener.bind((address, cfg.port))
            listener.listen(64)
            print(f"Home dashboard {cfg.interface} {address}:{cfg.port}", flush=True)
            last = address
            app = application(cfg, address, httpx.AsyncHTTPTransport(uds=upstream))
            server = instance(app, limit=40)
            task = asyncio.create_task(server.serve(sockets=[listener]))
            while not stop.is_set() and cfg.address() == address:
                if task.done():
                    await task
                    raise RuntimeError("Dashboard listener failed")
                await asyncio.sleep(1)
            server.should_exit = True
            await task


if __name__ == "__main__":
    cfg = Network.model_validate(
        tomllib.loads(Path(os.environ["LAB_LAN_CONFIG"]).read_text())
    )
    upstream = os.environ["LAB_CONSOLE_SOCKET"]
    constrain(bind=cfg.port, unix=upstream)
    asyncio.run(serve(cfg, upstream))
