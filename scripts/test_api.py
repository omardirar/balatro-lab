#!/usr/bin/env python3
"""API client for testing Balatro Lab endpoints."""

import asyncio

from httpx import AsyncClient, HTTPStatusError


class APIClient:
    """Async HTTP client for Balatro Lab API."""
    
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.client = AsyncClient(base_url=base_url)
    
    async def health_check(self):
        """Check API health."""
        async with self.client.get("/health") as response:
            return response.json()
    
    async def list_agents(self):
        """List all agents."""
        async with self.client.get("/agents/") as response:
            return response.json()
    
    async def get_agent(self, agent_id: int):
        """Get a specific agent."""
        async with self.client.get(f"/agents/{agent_id}") as response:
            return response.json()
    
    async def create_agent(self, name: str, type: str, capabilities: list) -> dict:
        """Create a new agent."""
        payload = {
            "name": name,
            "type": type,
            "capabilities": capabilities
        }
        async with self.client.post("/agents/", json=payload) as response:
            return response.json()
    
    async def list_tasks(self):
        """List all tasks."""
        async with self.client.get("/tasks/") as response:
            return response.json()
    
    async def create_task(self, title: str, description: str | None = None) -> dict:
        """Create a new task."""
        payload = {
            "title": title,
            "description": description or "",
            "priority": 0
        }
        async with self.client.post("/tasks/", json=payload) as response:
            return response.json()
    
    async def list_experiments(self):
        """List all experiments."""
        async with self.client.get("/experiments/") as response:
            return response.json()
    
    async def create_experiment(self, name: str, goal: str, config: str | None = None) -> dict:
        """Create a new experiment."""
        payload = {
            "name": name,
            "goal": goal,
            "config": config or "{}"
        }
        async with self.client.post("/experiments/", json=payload) as response:
            return response.json()
    
    async def list_benchmarks(self):
        """List all benchmarks."""
        async with self.client.get("/benchmarks/") as response:
            return response.json()
    
    async def create_benchmark(self, name: str, parameters: str | None = None) -> dict:
        """Create a new benchmark."""
        payload = {
            "name": name,
            "parameters": parameters or "{}"
        }
        async with self.client.post("/benchmarks/", json=payload) as response:
            return response.json()


async def run_tests():
    """Run integration tests against the API."""
    api = APIClient()
    results = []
    
    print("="*60)
    print("Balatro Lab API Integration Tests")
    print("="*60 + "\n")
    
    # Test health endpoint
    print("[1/7] Testing /health endpoint...")
    try:
        health = await api.health_check()
        print(f"  ✓ Status: {health.get('status', 'unknown')}")
        results.append(("Health Check", True, None))
    except HTTPStatusError as e:
        print(f"  ✗ Failed: {e}")
        results.append(("Health Check", False, str(e)))
    
    # Test list agents
    print("\n[2/7] Listing agents...")
    try:
        agents = await api.list_agents()
        print(f"  ✓ Found {len(agents)} agents")
        for agent in agents[:3]:  # Show first 3
            print(f"    - {agent['name']} ({agent['type']})")
        results.append(("List Agents", True, None))
    except HTTPStatusError as e:
        print(f"  ✗ Failed: {e}")
        results.append(("List Agents", False, str(e)))
    
    # Test create agent
    print("\n[3/7] Creating test agent...")
    try:
        new_agent = await api.create_agent(
            name="Test Agent",
            type="test",
            capabilities=["test_capability"]
        )
        print(f"  ✓ Created agent ID: {new_agent['id']}")
        results.append(("Create Agent", True, None))
    except HTTPStatusError as e:
        print(f"  ✗ Failed: {e}")
        results.append(("Create Agent", False, str(e)))
    
    # Test list tasks
    print("\n[4/7] Listing tasks...")
    try:
        tasks = await api.list_tasks()
        print(f"  ✓ Found {len(tasks)} tasks")
        for task in tasks[:3]:
            print(f"    - {task['title']} (priority: {task['priority']})")
        results.append(("List Tasks", True, None))
    except HTTPStatusError as e:
        print(f"  ✗ Failed: {e}")
        results.append(("List Tasks", False, str(e)))
    
    # Test create task
    print("\n[5/7] Creating test task...")
    try:
        new_task = await api.create_task(
            title="Test Task",
            description="Testing task creation"
        )
        print(f"  ✓ Created task ID: {new_task['id']}")
        results.append(("Create Task", True, None))
    except HTTPStatusError as e:
        print(f"  ✗ Failed: {e}")
        results.append(("Create Task", False, str(e)))
    
    # Test list experiments
    print("\n[6/7] Listing experiments...")
    try:
        experiments = await api.list_experiments()
        print(f"  ✓ Found {len(experiments)} experiments")
        for exp in experiments[:3]:
            print(f"    - {exp['name']}: {exp['goal'][:50]}...")
        results.append(("List Experiments", True, None))
    except HTTPStatusError as e:
        print(f"  ✗ Failed: {e}")
        results.append(("List Experiments", False, str(e)))
    
    # Test list benchmarks
    print("\n[7/7] Listing benchmarks...")
    try:
        benchmarks = await api.list_benchmarks()
        print(f"  ✓ Found {len(benchmarks)} benchmarks")
        for bench in benchmarks[:3]:
            print(f"    - {bench['name']}")
        results.append(("List Benchmarks", True, None))
    except HTTPStatusError as e:
        print(f"  ✗ Failed: {e}")
        results.append(("List Benchmarks", False, str(e)))
    
    # Print summary
    print("\n" + "="*60)
    print("Test Summary")
    print("="*60)
    
    passed = sum(1 for _, success, _ in results if success)
    failed = len(results) - passed
    
    for name, success, error in results:
        status = "✓ PASS" if success else "✗ FAIL"
        print(f"{status}: {name}")
        if error and not success:
            print(f"      Error: {error[:100]}")
    
    print(f"\nTotal: {passed}/{len(results)} tests passed")
    
    if failed == 0:
        print("\n🎉 All tests passed!")
    else:
        print(f"\n⚠️  {failed} test(s) failed")
    
    return results


if __name__ == "__main__":
    try:
        asyncio.run(run_tests())
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
    except Exception as e:
        print(f"\nError running tests: {e}")
