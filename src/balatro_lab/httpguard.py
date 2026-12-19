"""Small, explicit browser surface for the LAN and loopback dashboard."""

import re

from fastapi import Request
from fastapi.responses import JSONResponse

from .protocol import strict_loads

READ = re.compile(
    r"/api/lab/(programme|snapshot|stream|overview|activity|notes|memory|experiments(?:/[1-9][0-9]{0,17}(?:/(events|samples))?)?|models|matrix|digests|conversation|health)"
)
WRITE = re.compile(
    r"/api/lab/(control/(jobs|autonomy|research|benchmark|jobs/[1-9][0-9]{0,17}/(stop|priority))|memory|conversation|digests(?:/settings)?)"
)
ASSETS = re.compile(
    r"/lab/(index\.html|app\.js|style\.css|manifest\.webmanifest|sw\.js|mark\.svg|icon-(180|192|512)\.png|[a-z0-9-]+\.woff2)?"
)
SECURITY_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
}


def error(status, message):
    return JSONResponse(
        {"detail": message}, status_code=status, headers=SECURITY_HEADERS
    )


async def validate(request: Request, origin: str, *, upstream=False):
    """Browser controls must be same-origin. The private Unix peer has no browser origin."""
    path = request.scope["path"]
    hdr = request.headers
    if len(request.scope.get("query_string", b"")) > 2048:
        return error(414, "Query too long")
    if request.scope.get("raw_path", path.encode()) != path.encode():
        return error(400, "Use canonical URLs")
    if len(hdr.getlist("host")) != 1 or any(
        len(hdr.getlist(k)) > 1
        for k in (
            "origin",
            "content-type",
            "content-length",
            "x-lab-action",
            "sec-fetch-site",
        )
    ):
        return error(400, "Ambiguous request")
    if "origin" in hdr and hdr["origin"] != origin:
        return error(403, "Origin denied")
    if path.startswith("/api/") and hdr.get("sec-fetch-site", "same-origin") not in (
        "same-origin",
        "none",
    ):
        return error(403, "Cross-site request denied")
    if request.method in ("GET", "HEAD"):
        if not (
            path in ("/", "/lab") or READ.fullmatch(path) or ASSETS.fullmatch(path)
        ):
            return error(404, "Unknown dashboard route")
        if hdr.get("content-length", "0") != "0" or "transfer-encoding" in hdr:
            return error(400, "Unexpected body")
        return None
    if request.method != "POST" or not WRITE.fullmatch(path):
        return error(404, "Unknown dashboard operation")
    if (not upstream and hdr.get("origin") != origin) or hdr.get(
        "x-lab-action"
    ) != "confirm":
        return error(403, "Same-origin operator action required")
    if hdr.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return error(415, "JSON body required")
    if "content-encoding" in hdr or "transfer-encoding" in hdr:
        return error(400, "Unsupported body encoding")
    try:
        size = int(hdr.get("content-length", 0))
        if not 1 <= size <= 8192:
            return error(413, "Body must be 1 to 8192 bytes")
        raw = await request.body()
        if len(raw) != size or not isinstance(strict_loads(raw), dict):
            return error(400, "Invalid body")
    except (ValueError, TypeError):
        return error(400, "Invalid JSON")
    return None


def protected(response):
    response.headers.update(SECURITY_HEADERS)
    return response
