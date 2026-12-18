# Balatro Lab API Guide

## Overview

The Balatro Lab provides a RESTful API for managing AI agents, research tasks, experiments, and benchmarks. This guide covers all available endpoints, request/response formats, and usage examples.

## Base URL

```
http://localhost:8000
```

Change the port if you're using a different one (e.g., `http://localhost:8001`).

---

## Endpoints

### Health Check

Verify API connectivity:

```bash
GET /health
```

**Response:**
```json
{
  "status": "ok",
  "service": "Balatro Lab API",
  "version": "0.1.0"
}
```

---

### Agents

Manage AI agents in the system:

#### List All Agents

```bash
GET /agents/
```

**Response:**
```json
[
  {
    "id": 1,
    "name": "Strategy Explorer",
    "type": "reinforcement_learning",
    "capabilities": ["tree_search", "policy_optimization"],
    "status": "idle",
    "created_at": "2024-01-15T10:30:00Z"
  }
]
```

#### Get Agent Details

```bash
GET /agents/{agent_id}
```

#### Create New Agent

```bash
POST /agents/
Content-Type: application/json

{
  "name": "Joker Analyst",
  "type": "reinforcement_learning",
  "capabilities": ["joker_interaction", "synergy_detection"],
  "initial_prompt": "Analyze joker synergies and their multiplier effects"
}
```

---

### Tasks

Manage research tasks:

#### List All Tasks

```bash
GET /tasks/
```

**Response:**
```json
[
  {
    "id": 1,
    "title": "Analyze Joker Combinations",
    "description": "Evaluate all possible joker combinations",
    "priority": 1,
    "status": "pending",
    "estimated_duration_seconds": 3600,
    "created_at": "2024-01-15T10:35:00Z"
  }
]
```

#### Create New Task

```bash
POST /tasks/
Content-Type: application/json

{
  "title": "Evaluate Multiplier Synergies",
  "description": "Find joker combinations that maximize multipliers",
  "priority": 2,
  "estimated_duration_seconds": 7200
}
```

---

### Experiments

Manage research experiments:

#### List All Experiments

```bash
GET /experiments/
```

**Response:**
```json
[
  {
    "id": 1,
    "name": "joker_synergy_study",
    "goal": "Discover unexpected joker interactions",
    "config": "{\"jokers\": [\"crazy_eddie\", \"gilded_chips\"]}",
    "status": "planning",
    "created_at": "2024-01-15T10:40:00Z"
  }
]
```

#### Create New Experiment

```bash
POST /experiments/
Content-Type: application/json

{
  "name": "deck_density_comparison",
  "goal": "Compare sparse vs dense deck strategies",
  "config": "{\"deck_sizes\": [32, 46, 52]}"
}
```

---

### Benchmarks

Manage benchmark configurations:

#### List All Benchmarks

```bash
GET /benchmarks/
```

**Response:**
```json
[
  {
    "id": 1,
    "name": "base_ace",
    "parameters": "{\"hand\": [\"ace_spade\"]}",
    "score": null,
    "metadata": "{\"description\": \"Starting point for strategy exploration\"}",
    "created_at": "2024-01-15T10:45:00Z"
  }
]
```

#### Create New Benchmark

```bash
POST /benchmarks/
Content-Type: application/json

{
  "name": "round_3_challenge",
  "parameters": "{\"scoring_target\": 25, \"rounds\": 5}",
  "metadata": "{\"difficulty\": \"medium\"}"
}
```

---

## Error Handling

The API uses standard HTTP status codes:

| Status Code | Meaning | Response Field |
|-------------|---------|----------------|
| 200 | Success | Response data |
| 201 | Created | New resource data |
| 400 | Bad Request | `detail` with error message |
| 404 | Not Found | `detail` with resource info |
| 500 | Internal Error | `detail` with error description |

**Example Error Response:**
```json
{
  "detail": "Agent with ID 999 not found"
}
```

---

## Database Initialization

### Initialize Database with Sample Data

Run the initialization script:

```bash
cd /home/omz/Projects/balatro-lab
python scripts/init_db.py
```

This creates:
- Database tables (agents, tasks, experiments, benchmarks)
- Sample AI agents (Strategy Explorer, Pattern Recognizer, Simulator Runner)
- Sample tasks and experiments
- Sample benchmark configurations

### Manual Database Reset

To reset the database to a clean state:

```python
from backend.models.database import engine, Base

async def reset_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
```

---

## API Client Usage

Use the provided test client for integration testing:

```bash
cd /home/omz/Projects/balatro-lab
python scripts/test_api.py
```

This script tests all endpoints and validates API functionality.

### Python Integration Example

```python
import httpx
import asyncio

async def main():
    async with httpx.AsyncClient() as client:
        # Health check
        response = await client.get("http://localhost:8000/health")
        print(response.json())
        
        # Create agent
        payload = {
            "name": "New Agent",
            "type": "pattern_matching",
            "capabilities": ["hand_analysis"]
        }
        response = await client.post(
            "http://localhost:8000/agents/",
            json=payload
        )
        print(response.json())

asyncio.run(main())
```

---

## Environment Variables

### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `sqlite+aiosqlite:///./balatro_lab.db` | Database connection string |
| `HOST` | `127.0.0.1` | Server bind address |
| `PORT` | `8000` | Server port |

### Launch with Custom Config

```bash
export DATABASE_URL="sqlite+aiosqlite:///./my_lab.db"
uvicorn backend.app:app --host 127.0.0.1 --port 8001
```

---

## Next Steps

1. **Initialize the database:** Run `python scripts/init_db.py`
2. **Test the API:** Run `python scripts/test_api.py` (requires server running)
3. **Start the server:** Run one of:
   - Development mode: `python backend/app/__init__.py`
   - uvicorn with config: `uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload`
4. **Explore OpenAPI docs:** Visit `http://localhost:8000/docs`

---

## Security Notes

- The server binds to `127.0.0.1` only (not `0.0.0.0`) for development security
- CORS is restricted to localhost origins only

---

## Troubleshooting

### Database Not Found

```bash
# Check if database file exists
ls -la balatro_lab.db

# Initialize fresh
python scripts/init_db.py
```

### Port Already in Use

```bash
# Change port in .env or use --port flag
uvicorn backend.app:app --reload --port 8001
```

---

## Additional Resources

- [Architecture Documentation](../architecture.md)
- [Development Roadmap](./roadmap.md)
- [Risk Analysis](./risks.md)
