# Balatro Lab Architecture

## Overview

An autonomous AI research laboratory system for exploring the Balatro card game strategy space, featuring local LLM inference, persistent state management, and a React/Next.js monitoring dashboard.

## System Components

```
┌─────────────────────────────────────────────────────────────────┐
│                        balatro-lab                                │
│                                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌─────────────────────┐   │
│  │   FastAPI    │  │   SQLite     │  │  React/Next.js      │   │
│  │   Backend    │  │   Database   │  │   Dashboard         │   │
│  └──────────────┘  └──────────────┘  └─────────────────────┘   │
│         │                │                   │                  │
│         ▼                ▼                   ▼                  │
│  ┌─────────────────────────────────────────────────────┐        │
│  │                    Orchestrator                       │        │
│  │  ┌──────────────┐  ┌──────────────┐  ┌────────────┐ │        │
│  │  │   Task Queue │  │  Recovery    │  │  Metrics   │ │        │
│  │  │              │  │   Manager    │  │   Tracker  │ │        │
│  │  └──────────────┘  └──────────────┘  └────────────┘ │        │
│  └─────────────────────────────────────────────────────┘        │
│         │                                                         │
│         ▼                                                         │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │              Research & Simulation Layer                   │    │
│  │  ┌──────────────┐  ┌──────────────┐  ┌─────────────────┐ │    │
│  │  │   Rust       │  │   Python     │  │    Local         │ │    │
│  │  │   Simulator  │  │   Research   │  │   Ollama LLM     │ │    │
│  │  └──────────────┘  └──────────────┘  └─────────────────┘ │    │
│  └─────────────────────────────────────────────────────────┘    │
│         │                                                         │
│         ▼                                                         │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │                    Data Layer                              │    │
│  │  ┌──────────────┐  ┌──────────────┐  ┌─────────────────┐ │    │
│  │  │   Experiments│  │   Benchmarks │  │   Research      │ │    │
│  │  │   Data       │  │   Results    │  │   Papers        │ │    │
│  │  └──────────────┘  └──────────────┘  └─────────────────┘ │    │
│  └─────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
```

## Technology Stack

### Backend
- **FastAPI** - Async web framework with automatic docs
- **SQLAlchemy** - ORM for database abstraction
- **aiosqlite** - Async SQLite driver
- **Uvicorn** - ASGI server

### Frontend
- **React** - UI library
- **Next.js** - Framework with routing and SSR
- **Tailwind CSS** - Utility-first styling
- **Recharts** - Charts for metrics visualization

### AI/ML
- **Ollama** - Local LLM inference (Llama 3.2, Mistral, etc.)
- **LangChain** - LLM orchestration
- **PyTorch** - Machine learning (future)

### Simulation
- **Rust** - High-performance game simulation
- **Python bindings** - For research pipeline integration

### DevOps
- **Git** - Version control
- **GitHub Actions** - CI/CD
- **Docker** - Optional containerization

## Directory Structure

```
balatro-lab/
├── backend/                 # FastAPI application
│   ├── api/                # API routes
│   │   ├── v1/            # Versioned endpoints
│   │   │   ├── agent/     # Agent orchestration APIs
│   │   │   ├── research/  # Research pipeline APIs
│   |--- benchmarks/       # Benchmark results
│   ├── models/             # SQLAlchemy models
│   ├── db/                 # Database config, migrations
│   ├── services/           # Business logic
│   └── main.py            # Application entrypoint
├── src/                    # Python source code
│   └── balatro_lab/       # Package for shared utilities
│       ├── engine/        # Balatro game engine
│       │   ├── models.py  # Game state data classes
│       │   ├── actions.py # Player and dealer moves
│       │   └── evaluator.py # Win conditions scoring
│       └── research/      # Research utilities
│           └── ...
├── engine/                 # Rust Balatro simulator
│   ├── balatro_simulator.rs
│   ├── Cargo.toml
│   └── README.md
├── models/                 # ML model artifacts
│   └── ...
├── data/                   # Research data
│   ├── experiments/       # Experiment results
│   ├── benchmarks/       # Performance benchmarks
│   └── papers/           # Research paper drafts
├── docs/                   # Documentation
│   ├── architecture.md
│   ├── roadmap.md
│   └── risks.md
├── scripts/                # Utility scripts
│   ├── init_db.sh
│   ├── backup_db.sh
│   └── ...
├── tests/                  # Test suite
│   ├── test_api.py
│   ├── test_engine.py
│   └── conftest.py
├── pyproject.toml         # Project configuration
├── README.md              # User documentation
└── requirements.txt       # Python runtime dependencies
```

## API Endpoints (Planned)

### Agent Orchestration
- `POST /api/v1/agent/tasks` - Submit new research task
- `GET /api/v1/agent/tasks/{id}` - Get task status
- `POST /api/v1/agent/recovery` - Trigger recovery from failure
- `GET /api/v1/agent/stats` - Agent performance metrics

### Research Pipeline
- `POST /api/v1/research/experiments` - Create experiment
- `GET /api/v1/research/experiments/{id}` - Get experiment status
- `POST /api/v1/research/benchmarks` - Run benchmark suite
- `GET /api/v1/research/results` - Query benchmark results

### System Status
- `GET /health` - Health check
- `GET /ready` - Readiness probe
- `GET /metrics` - Prometheus metrics (optional)

## Database Schema

### Tables

#### agents
| Column | Type | Description |
|--------|------|-------------|
| id | INTEGER PK | Agent identifier |
| name | TEXT | Agent display name |
| config | TEXT | JSON config |
| status | TEXT | Running/Stopped/Error |
| created_at | TIMESTAMP | Creation time |
| updated_at | TIMESTAMP | Last update |

#### tasks
| Column | Type | Description |
|--------|------|-------------|
| id | INTEGER PK | Task identifier |
| agent_id | INTEGER FK | Foreign key to agents |
| description | TEXT | Task description |
| status | TEXT | Pending/Running/Completed/Error |
| progress | REAL | Progress percentage |
| metadata | TEXT | JSON task metadata |
| created_at | TIMESTAMP | Creation time |
| completed_at | TIMESTAMP | Completion time |

#### experiments
| Column | Type | Description |
|--------|------|-------------|
| id | INTEGER PK | Experiment identifier |
| name | TEXT | Experiment name |
| config | TEXT | JSON experiment config |
| status | TEXT | Active/Completed/Failed |
| results_dir | TEXT | Results storage path |
| created_at | TIMESTAMP | Creation time |
| completed_at | TIMESTAMP | Completion time |

#### benchmarks
| Column | Type | Description |
|--------|------|-------------|
| id | INTEGER PK | Benchmark identifier |
| experiment_id | INTEGER FK | Foreign key to experiments |
| benchmark_name | TEXT | Benchmark name |
| parameters | TEXT | JSON test parameters |
| results | TEXT | JSON benchmark results |
| metrics | TEXT | JSON performance metrics |

#### research_notes
| Column | Type | Description |
|--------|------|-------------|
| id | INTEGER PK | Note identifier |
| title | TEXT | Note title |
| content | TEXT | Note markdown content |
| tags | TEXT | Comma-separated tags |
| created_at | TIMESTAMP | Creation time |

## Security Considerations

- Local inference only (no external API calls)
- Input validation on all endpoints
- Rate limiting for resource-heavy operations
- Database connection pooling with timeout
- Graceful error handling and recovery

## Performance Targets

- Response time p95: < 100ms for simple endpoints
- Response time p95: < 2s for simulation tasks
- Task throughput: 10+ concurrent research tasks
- Database: Async operations with connection pooling
- Memory usage: Optimize for RTX 4080 VRAM (avoid excessive GPU memory in training)
