from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.models.database import engine, init_db
from backend.routers.catalog import router
from backend.routers.console import router as dashboard
from backend.routers.health import router as status
from backend.routers.research import router as research
from balatro_lab import notebook, store
from balatro_lab.httpguard import error, protected, validate


@asynccontextmanager
async def lifespan(app):
    await init_db()
    store.init()
    notebook.initialize()
    yield
    await engine.dispose()


app = FastAPI(title="Balatro Lab API", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
console = FastAPI(
    openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False
)
console.include_router(dashboard, prefix="/api/lab")
app.include_router(dashboard, prefix="/api/lab")


@console.middleware("http")
async def private(request: Request, call_next):
    if request.headers.get("host") != "lab":
        return error(403, "Private host required")
    denial = await validate(request, "http://lab", upstream=True)
    if denial is not None:
        return denial
    return protected(await call_next(request))


@app.middleware("http")
async def local(request: Request, call_next):
    origin = request.headers.get("origin")
    expected = "http://" + request.headers.get("host", "")
    if (
        origin
        and origin != expected
        or request.headers.get("sec-fetch-site") == "cross-site"
        and request.method != "GET"
    ):
        return error(403, "Cross-origin access denied")
    if request.url.path.startswith(("/api/lab/", "/lab/")):
        denial = await validate(request, expected)
        if denial is not None:
            return denial
    return protected(await call_next(request))


@app.get("/")
def root():
    return {"service": "Balatro Lab API", "status": "healthy"}


@app.get("/health")
async def health():
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return {"status": "healthy", "database": "connected"}


app.include_router(router, prefix="/api")
app.include_router(status, prefix="/api")
app.include_router(research, prefix="/api")
app.mount(
    "/lab",
    StaticFiles(
        directory=store.ROOT / "apps/dashboard/dist", html=True, check_dir=False
    ),
)
