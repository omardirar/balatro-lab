"""FastAPI application factory and router registration."""

import logging
from datetime import UTC, datetime

import sqlalchemy.exc
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.models.database import engine, init_db
from backend.routers.agents import router as agents_router
from backend.routers.benchmarks import router as benchmarks_router
from backend.routers.experiments import router as experiments_router
from backend.routers.health import router as health_router
from backend.routers.tasks import router as tasks_router

# Create FastAPI application
app = FastAPI(
    title="Balatro Lab API",
    description="Research pipeline for Balatro AI strategies",
    version="0.1.0",
)

# Add CORS middleware (localhost only for development security)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


# Request logging middleware
@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all API requests."""
    logger = logging.getLogger("uvicorn.error")
    
    # Log request details
    logger.info(f"Request: {request.method} {request.url.path}")
    
    response = await call_next(request)
    return response


@app.on_event("startup")
async def on_startup():
    """Initialize database tables on startup."""
    logger = logging.getLogger("uvicorn.info")
    try:
        await init_db()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        raise


@app.get("/", tags=["Root"])
async def root():
    """Health check endpoint."""
    return {
        "service": "Balatro Lab API",
        "status": "healthy",
        "version": "0.1.0",
        "docs": "/docs",
    }


@app.get("/health", tags=["Health"])
async def health_check():
    """Detailed health check."""
    import os
    
    db_status = "unknown"
    try:
        async with engine.begin() as conn:
            await conn.execute(sqlalchemy.text("SELECT 1"))
        db_status = "connected"
    except sqlalchemy.exc.OperationalError:
        # Fall back to checking SQLite file exists
        db_path = engine.url.database
        db_status = "file_exists" if os.path.exists(db_path) else "file_missing"
    except Exception as e:
        db_status = f"error: {type(e).__name__}"
    
    return {
        "status": "healthy",
        "database": db_status,
        "timestamp": datetime.now(UTC).isoformat(),
    }


# Include routers
app.include_router(health_router, prefix="/api")
app.include_router(agents_router, prefix="/api/agents", tags=["Agents"])
app.include_router(tasks_router, prefix="/api/tasks", tags=["Tasks"])
app.include_router(experiments_router, prefix="/api/experiments", tags=["Experiments"])
app.include_router(benchmarks_router, prefix="/api/benchmarks", tags=["Benchmarks"])


if __name__ == "__main__":
    # Run development server (localhost only for security)
    uvicorn.run(
        "backend.app:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )
