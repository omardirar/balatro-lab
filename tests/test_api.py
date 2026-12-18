"""Basic API integration tests for Balatro Lab."""

from httpx import AsyncClient


async def test_root_endpoint():
    """Test root health check endpoint."""
    async with AsyncClient(base_url="http://127.0.0.1:8000") as ac:
        response = await ac.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["service"] == "Balatro Lab API"
        assert data["status"] == "healthy"


async def test_health_endpoint():
    """Test detailed health check endpoint."""
    async with AsyncClient(base_url="http://127.0.0.1:8000") as ac:
        response = await ac.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "database" in data


async def test_agents_list():
    """Test agents list endpoint."""
    async with AsyncClient(base_url="http://127.0.0.1:8000") as ac:
        response = await ac.get("/api/agents/")
        assert response.status_code == 200


async def test_benchmarks_list():
    """Test benchmarks list endpoint."""
    async with AsyncClient(base_url="http://127.0.0.1:8000") as ac:
        response = await ac.get("/api/benchmarks/")
        assert response.status_code == 200


async def test_experiments_list():
    """Test experiments list endpoint."""
    async with AsyncClient(base_url="http://127.0.0.1:8000") as ac:
        response = await ac.get("/api/experiments/")
        assert response.status_code == 200


async def test_tasks_list():
    """Test tasks list endpoint."""
    async with AsyncClient(base_url="http://127.0.0.1:8000") as ac:
        response = await ac.get("/api/tasks/")
        assert response.status_code == 200
