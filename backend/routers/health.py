"""Health check and status endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter

router = APIRouter()


@router.get("/status")
async def get_status():
    """Get system status information."""
    return {
        "status": "ok",
        "version": "0.1.0",
        "timestamp": datetime.now(UTC).isoformat(),
    }
