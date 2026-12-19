"""Public research reader. No caller-supplied URLs, credentials, scripts or redirects."""

import asyncio
import base64
import html
import os
import re
import socket
import time
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .artifacts import sha
from .protocol import strict_loads

PINS = {
    "sortedcontainers": (
        "2.4.0",
        "a163dcaede0f1c021485e957a39245190e74249897e2ae4b2aa38595db237ee0",
        "Apache-2.0",
    ),
    "more-itertools": (
        "10.5.0",
        "037b0d3203ce90cca8ab1defbbdac29d5f993fc20131f3664dc8d6acfa872aef",
        "MIT",
    ),
}
DOCS = {
    "python": "https://docs.python.org/3.12/library/",
    "pytorch": "https://docs.pytorch.org/docs/stable/",
    "jax": "https://docs.jax.dev/en/latest/",
    "sortedcontainers": "https://grantjenks.com/docs/sortedcontainers/",
    "numpy": "https://numpy.org/doc/stable/",
    "rust": "https://doc.rust-lang.org/std/",
    "sklearn": "https://scikit-learn.org/stable/",
    "gymnasium": "https://gymnasium.farama.org/",
}


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: Literal[
        "pypi",
        "github",
        "repositories",
        "arxiv",
        "papers",
        "docs",
        "wheel",
        "crates",
        "file",
        "snapshot",
    ]
    key: str = Field(
        min_length=1, max_length=160, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._+ /-]*$"
    )


def download(url):
    with httpx.stream(
        "GET",
        url,
        timeout=12,
        follow_redirects=False,
        trust_env=False,
        headers={"Accept-Encoding": "identity", "User-Agent": "BalatroLab/1.0"},
    ) as response:
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError("Expected uncompressed source")
        raw = bytearray()
        for part in response.iter_raw(16384):
            raw.extend(part)
            if len(raw) > 4 << 20:
                raise ValueError("Source exceeds byte limit")
        return bytes(raw)


def read_source(req):
    provider, key = req.provider, req.key
    if ".." in key or "//" in key:
        raise ValueError("Invalid identifier")
    escaped = quote(key, safe="")
    version = licence = None
    if provider in ("pypi", "wheel"):
        if provider == "wheel" and key not in PINS:
            raise ValueError("Unapproved dependency")
        suffix = "/" + PINS[key][0] if key in PINS else ""
        url = f"https://pypi.org/pypi/{escaped}{suffix}/json"
    elif provider == "crates":
        url = f"https://crates.io/api/v1/crates/{escaped}"
    elif provider == "repositories":
        url = f"https://api.github.com/search/repositories?q={escaped}&per_page=6"
    elif provider == "github":
        if key.count("/") != 1:
            raise ValueError("Expected owner/repository")
        url = f"https://api.github.com/repos/{key}"
    elif provider == "snapshot":
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+/[a-f0-9]{40}", key):
            raise ValueError("Expected owner/repository/full-commit")
        repo, version = key.rsplit("/", 1)
        url = f"https://codeload.github.com/{repo}/zip/{version}"
    elif provider == "file":
        owner, repo, version, path = key.split("/", 3)
        if not re.fullmatch("[0-9a-f]{40}", version):
            raise ValueError("Use a full commit id")
        url = f"https://raw.githubusercontent.com/{owner}/{repo}/{version}/{path}"
    elif provider == "papers":
        url = f"https://export.arxiv.org/api/query?search_query=all:{escaped}&max_results=4"
    elif provider == "arxiv":
        url = f"https://arxiv.org/abs/{escaped}"
    else:
        for domain, base in DOCS.items():
            if key.startswith(base.removeprefix("https://")):
                key = domain + "/" + key.removeprefix(base.removeprefix("https://"))
        site, path = key.split("/", 1)
        if site not in DOCS:
            raise ValueError("Unknown documentation origin")
        url = DOCS[site] + quote(path)
    raw = download(url)
    payload = {}
    if provider == "snapshot":
        if not raw.startswith(b"PK\x03\x04"):
            raise ValueError("Expected repository archive")
        payload["body"] = base64.b64encode(raw).decode()
        text = "Pinned repository archive. Read files with the file tool."
    else:
        text = raw.decode(errors="replace")
    if provider in ("pypi", "wheel"):
        package = strict_loads(raw)
        info = package["info"]
        version = info["version"]
        licence = str(
            info.get("license_expression") or info.get("license") or "unknown"
        )[:150]
        text = (
            str(
                {
                    k: info.get(k)
                    for k in (
                        "name",
                        "summary",
                        "requires_python",
                        "project_urls",
                        "requires_dist",
                    )
                }
            )[:1400]
            + str([r.get("upload_time") for r in package["urls"][:1]])
            + info.get("description", "")
        )
        if provider == "wheel":
            pin, digest, licence = PINS[key]
            if version != pin:
                raise ValueError("Version mismatch")
            item = next(
                (
                    u
                    for u in package["urls"]
                    if u["digests"]["sha256"] == digest and not u["yanked"]
                ),
                None,
            )
            if not item or not re.fullmatch(
                r"https://files\.pythonhosted\.org/packages/[a-zA-Z0-9_./-]+-none-any\.whl",
                item["url"],
            ):
                raise ValueError("Missing reviewed wheel")
            url = item["url"]
            raw = download(url)
            if sha(raw) != digest or len(raw) > 256000:
                raise ValueError("Wheel verification failed")
            payload["body"] = base64.b64encode(raw).decode()
            text = item["filename"]
    elif provider == "github":
        info = strict_loads(raw)
        licence = (info.get("license") or {}).get("spdx_id")
        commit = strict_loads(download(url + "/commits?per_page=1"))[0]["sha"]
        version = commit
        text = str(
            {
                k: info.get(k)
                for k in (
                    "description",
                    "language",
                    "pushed_at",
                    "archived",
                    "homepage",
                    "open_issues_count",
                )
            }
        )
        try:
            text += "\n" + base64.b64decode(
                strict_loads(download(url + "/readme?ref=" + commit))["content"]
            ).decode(errors="replace")
        except (httpx.HTTPError, ValueError, KeyError):
            pass
    elif provider == "repositories":
        text = str(
            [
                {
                    k: i.get(k)
                    for k in ("full_name", "description", "pushed_at", "html_url")
                }
                for i in strict_loads(raw)["items"]
            ]
        )
    elif provider in ("docs", "arxiv", "papers"):
        text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
        text = " ".join(html.unescape(re.sub("<[^>]*>", " ", text)).split())
    return dict(
        provider=provider,
        key=key,
        url=url,
        version=version,
        licence=licence,
        retrieved=time.time(),
        sha256=sha(raw),
        bytes=len(raw),
        excerpt=text[:12000],
        excerpt_sha256=sha(text[:12000].encode()),
        **payload,
    )


def fetch(request):
    path = os.environ.get("LAB_READER_SOCKET")
    if not path:
        return read_source(request)
    with httpx.Client(
        transport=httpx.HTTPTransport(uds=path), trust_env=False, timeout=50
    ) as client:
        reply = client.post("http://reader/read", json=request.model_dump())
        if reply.status_code != 200:
            raise ValueError("Public source unavailable: " + request.key)
        return strict_loads(reply.content)


if __name__ == "__main__":
    import uvicorn
    from fastapi import FastAPI, HTTPException
    from fastapi import Request as Incoming

    from .netguard import constrain

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.post("/read")
    async def public_read(request: Incoming):
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 1024:
                raise HTTPException(413)
        try:
            req = Request.model_validate(strict_loads(raw))
            print("public read", req.provider, req.key, flush=True)
            return await asyncio.to_thread(read_source, req)
        except (KeyError, IndexError, ValueError, TypeError, httpx.HTTPError) as exc:
            raise HTTPException(422, "Public source unavailable") from exc

    listener = socket.socket(fileno=3)
    if listener.family != socket.AF_UNIX:
        raise RuntimeError("Expected private socket")
    constrain(connect=443, unix="/run/systemd/resolve/io.systemd.Resolve")
    asyncio.run(
        uvicorn.Server(
            uvicorn.Config(
                app,
                loop="asyncio",
                http="h11",
                ws="none",
                limit_concurrency=5,
                proxy_headers=False,
            )
        ).serve(sockets=[listener])
    )
