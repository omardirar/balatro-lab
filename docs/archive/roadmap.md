# Development Roadmap

## Phase 1: Foundation (Week 1-2)

### Goals
- Establish basic project structure and build system
- Create working FastAPI backend with SQLite database
- Implement core Balatro game engine in Rust
- Set up local Ollama integration
- Create initial React/Next.js dashboard skeleton

### Milestones

#### Week 1: Backend Foundation
- [x] **M1.1** Create architecture documentation (architecture.md, roadmap.md)
- [ ] **M1.2** Database schema design and migration scripts
- [ ] **M1.3** SQLAlchemy models for all database tables
- [ ] **M1.4** FastAPI application structure with health check endpoints
- [ ] **M1.5** Task queue implementation (async with priority support)
- [ ] **M1.6** Error handling and recovery mechanisms

#### Week 2: Game Engine & AI Integration
- [ ] **M2.1** Rust Balatro simulator core logic
- [ ] **M2.2** Python bindings for Rust engine (PyO3)
- [ ] **M2.3** Ollama client integration with local models
- [ ] **M2.4** Basic LLM agent prompt templates
- [ ] **M2.5** Initial React/Next.js project setup

### Deliverables by End of Phase 1
- Working FastAPI backend at `localhost:8000`
- Functional Balatro game engine (simulates hands)
- Dashboard UI with basic status displays
- Database with all required tables created

---

## Phase 2: Core Agent System (Week 3-4)

### Goals
- Implement autonomous agent orchestration
- Create research pipeline integration
- Add benchmark suite for evaluation
- Build experiment management system

### Milestones

#### Week 3: Agent Orchestration
- [ ] **M3.1** Agent state machine implementation
- [ ] **M3.2** Task-to-agent assignment logic
- [ ] **M3.3** LLM-based task generation from research goals
- [ ] **M3.4** Experiment configuration and scheduling
- [ ] **M3.5** Metrics collection and logging

#### Week 4: Research Pipeline
- [ ] **M4.1** Python research script interfaces
- [ ] **M4.2** Experiment result storage (SQL + filesystem)
- [ ] **M4.3** Benchmark suite implementation
- [ ] **M4.4** Dashboard experiment visualization
- [ ] **M4.5** Automated report generation

### Deliverables by End of Phase 2
- Autonomous agents running research tasks
- Experiment management dashboard
- Benchmark results storage and querying
- Ability to run full training experiments

---

## Phase 3: Advanced Features (Week 5-6)

### Goals
- ML model training integration
- Hyperparameter optimization
- Advanced analytics and visualization
- Paper generation support

### Milestones

#### Week 5: ML Integration
- [ ] **M5.1** PyTorch model definition for strategy learning
- [ ] **M5.2** Training loop with experiment tracking
- [ ] **M5.3** Hyperparameter search automation
- [ ] **M5.4** Model versioning and artifact storage
- [ ] **M5.5** A/B testing framework for strategy evaluation

#### Week 6: Advanced Analytics
- [ ] **M6.1** Performance profiling tools
- [ ] **M6.2** Strategy space exploration visualizations
- [ ] **M6.3** Paper draft generator from experiment results
- [ ] **M6.4** Citation tracking for research findings
- [ ] **M6.5** Integration with arXiv preprint API

### Deliverables by End of Phase 3
- ML models integrated into training pipeline
- Advanced dashboard charts and analytics
- Automated paper generation from results
- Strategy space visualization tools

---

## Phase 4: Polish & Deployment (Week 7-8)

### Goals
- Performance optimization
- Documentation completion
- CI/CD pipeline setup
- Release v1.0

### Milestones

#### Week 7: Optimization
- [ ] **M7.1** Database query optimization
- [ ] **M7.2** API endpoint performance tuning
- [ ] **M7.3** Memory usage profiling and reduction
- [ ] **M7.4** Concurrent task throughput improvements
- [ ] **M7.5** Docker containerization (optional)

#### Week 8: Deployment
- [ ] **M8.1** Final documentation audit
- [ ] **M8.2** Comprehensive user guide creation
- [ ] **M8.3** CI/CD pipeline setup (GitHub Actions)
- [ ] **M8.4** Automated testing on every commit
- [ ] **M8.5** Release v1.0 announcement

### Deliverables by End of Phase 4
- Performance-tuned production system
- Complete documentation suite
- Automated CI/CD pipeline
- Production-ready release v1.0

---

## Technical Dependencies

### External Services (Local Only)
- **Ollama** - LLM inference server
- **SQLite** - Embedded database (no external service needed)
- **GitHub Actions** - CI/CD hosting

### Python Packages (pyproject.toml)
```
fastapi==0.104.1
uvicorn[standard]==0.24.0
sqlalchemy==2.0.23
aiosqlite==0.19.0
pydantic==2.5.3
python-multipart==0.0.6
pyarrow==14.0.1
```

### Rust Dependencies (engine/Cargo.toml)
```
[dependencies]
serde = "1.0"
serde_json = "1.0"
rand = "0.8"
chrono = "0.4"
anyhow = "1.0"
tokio = { version = "1.35", features = ["full"] }

[build-dependencies]
cc = "1.0"
```

### Frontend Stack
```json
{
  "name": "@balatro-lab/dashboard",
  "version": "0.1.0",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start"
  },
  "dependencies": {
    "react": "^18.2.0",
    "next": "14.0.4",
    "react-dom": "^18.2.0",
    "tailwindcss": "^3.3.6",
    "recharts": "^2.10.3"
  }
}
```

---

## Success Criteria

### Phase 1 Completion
- [ ] FastAPI server running and accepting requests
- [ ] SQLite database with all tables created
- [ ] Dashboard UI accessible at /dashboard
- [ ] Game engine can simulate a complete Balatro hand

### Phase 2 Completion
- [ ] Agents autonomously assign tasks to themselves
- [ ] LLM can generate meaningful research prompts
- [ ] Experiments can be run and results stored
- [ ] Benchmark suite reports performance metrics

### Phase 3 Completion
- [ ] ML models train successfully on game data
- [ ] Hyperparameter optimization improves strategy scores
- [ ] Paper drafts generated from experiment results
- [ ] Dashboard shows advanced analytics

### Phase 4 Completion
- [ ] System runs at target performance levels
- [ ] All documentation is complete and accurate
- [ ] CI/CD pipeline passes all tests
- [ ] v1.0 release with production readiness

---

## Risk Mitigation

| Risk | Probability | Impact | Mitigation Strategy |
|------|-------------|--------|---------------------|
| Ollama local service failure | Medium | Medium | Implement retry logic, fallback prompts |
| Rust compilation issues | Medium | Low | Start with simple types, use existing crates |
| ML training OOM on RTX 4080 | Medium | High | Batch processing, gradient checkpointing |
| Database corruption | Low | High | Regular backups, WAL mode enabled |
| API rate limiting | N/A | N/A | N/A (local deployment) |

---

## Notes

This roadmap is designed for iterative development. We'll work through Phase 1 first, testing at each milestone before moving to the next. The Rust engine will be implemented early as it provides the core simulation capability needed by both Python research code and LLM agents.

Documentation will evolve alongside implementation, with this roadmap being updated as we complete phases and adjust scope based on real-world constraints.
