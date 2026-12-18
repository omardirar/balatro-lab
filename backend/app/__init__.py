from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import text
from backend.models.database import init_db, engine
from backend.routers.catalog import router
from backend.routers.health import router as status


@asynccontextmanager
async def lifespan(app):
    await init_db()
    yield
    await engine.dispose()


app = FastAPI(title="Balatro Lab API", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "testserver"])


@app.middleware("http")
async def local(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != "http://" + request.headers.get("host", ""):
        return JSONResponse({"detail": "Cross-origin access denied"}, 403)
    return await call_next(request)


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
