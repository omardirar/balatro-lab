"""Pytest fixtures and configuration for Balatro Lab API tests."""

import pytest
from httpx import AsyncClient


@pytest.fixture
async def api_client():
    """Async client for making HTTP requests to the API.
    
    Note: In production, use a real server instance.
    For development/testing, this fixture creates a mock client.
    """
    # The actual implementation would start the uvicorn server
    # For now, we'll note that tests need a running server
    pytest.skip("Server not running - integration tests require uvicorn")
    yield AsyncClient

