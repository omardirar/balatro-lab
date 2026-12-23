"""Private, socket-activated bridge from network namespaces to local Ollama."""

import asyncio
import os
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .autonomy import Direction
from .ollama import MODELS, local_client, response
from .protocol import strict_loads
from .scientist import Proposal, Review
from .studies import SCHEMAS


class Message(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    role: Literal["system", "assistant", "user"]
    content: str = Field(max_length=24000)


class Inference(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    model: Literal[*MODELS]
    stream: Literal[False]
    think: Literal[False]
    keep_alive: Literal[0, 45]
    format: dict | None = None
    options: dict
    messages: list[Message] = Field(min_length=1, max_length=10)

    def allowed(self):
        if self.options != {
            "seed": 41,
            "temperature": 0,
            "num_ctx": 32768,
            "num_predict": 900,
        }:
            raise ValueError("Unexpected inference options")
        if self.format not in (
            None,
            Proposal.model_json_schema(),
            Review.model_json_schema(),
            Direction.model_json_schema(),
            *(schema.model_json_schema() for schema in SCHEMAS),
        ):
            raise ValueError("Unexpected inference schema")
        return self.model_dump(exclude_none=True)


app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
gate = asyncio.Lock()


def local(path, payload=None):
    try:
        with local_client(180 if payload else 3) as client:
            return response(client, path, payload)
    except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
        raise HTTPException(503, "Local inference unavailable") from exc


@app.get("/api/tags")
def tags():
    return local("/api/tags")


@app.get("/api/ps")
def ps():
    return local("/api/ps")


@app.post("/api/chat")
async def infer(request: Request):
    raw = bytearray()
    async for part in request.stream():
        raw.extend(part)
        if len(raw) > 65536:
            raise HTTPException(413)
    try:
        body = Inference.model_validate(strict_loads(raw)).allowed()
    except (ValidationError, ValueError) as exc:
        raise HTTPException(422, "Invalid inference request") from exc
    async with gate:
        return await asyncio.to_thread(local, "/api/chat", body)


if __name__ == "__main__":
    import socket

    import uvicorn

    # Only activated via the Unix socket. Never bind an IP address.
    from .netguard import constrain

    constrain(connect=11434)
    listener = socket.socket(fileno=3)
    if listener.family != socket.AF_UNIX or os.environ.get("LAB_INFERENCE_SOCKET"):
        raise RuntimeError("Expected a private inference listener")
    config = uvicorn.Config(
        app,
        loop="asyncio",
        http="h11",
        ws="none",
        limit_concurrency=8,
        access_log=False,
        proxy_headers=False,
    )
    asyncio.run(uvicorn.Server(config).serve(sockets=[listener]))
