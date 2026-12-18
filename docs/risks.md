# Technical Risks and Dependencies

## Project Risks

### High Priority Risks

#### 1. Rust Engine Compilation
**Risk:** Rust Balatro simulator fails to compile due to complexity or missing dependencies.
- **Probability:** Medium
- **Impact:** High - Core simulation capability blocked
- **Mitigation:** 
  - Start with minimal implementation (simplified game rules)
  - Use well-established crates (rand, serde, chrono)
  - Test against known Balatro rule sets
  - Keep engine small and focused

#### 2. Ollama Local Service Dependency
**Risk:** External LLM service (Ollama) fails or is rate-limited.
- **Probability:** Medium
- **Impact:** Medium - Agents cannot generate tasks/prompts
- **Mitigation:**
  - Implement health checks before sending requests
  - Add retry logic with exponential backoff
  - Create fallback canned prompts for basic operations
  - Cache common model responses

#### 3. Memory Usage During Training
**Risk:** RTX 4080 16GB VRAM overflows during PyTorch training.
- **Probability:** Medium
- **Impact:** High - Training sessions crash
- **Mitigation:**
  - Use gradient checkpointing for large models
  - Process batches incrementally
  - Monitor memory with `watch -n1 nvidia-smi`
  - Implement model offloading to CPU when needed

### Medium Priority Risks

#### 4. Database Schema Changes
**Risk:** SQLAlchemy model changes break migrations.
- **Probability:** Low
- **Impact:** Medium - Data loss or corruption
- **Mitigation:**
  - Use Alembic for migrations
  - Keep schema simple where possible
  - Add proper indexes from the start
  - Regular database backups

#### 5. Frontend Build Failures
**Risk:** Next.js TypeScript compilation errors in React dashboard.
- **Probability:** Medium
- **Impact:** Medium - Dashboard unavailable
- **Mitigation:**
  - Use TypeScript strict mode with clear error messages
  - Write unit tests for components
  - Keep dependencies updated
  - Pin specific versions in package.json

#### 6. Concurrency Issues in Async Code
**Risk:** FastAPI async/await pitfalls or deadlock scenarios.
- **Probability:** Low
- **Impact:** Medium - Performance degradation or hangs
- **Mitigation:**
  - Use established async patterns from FastAPI examples
  - Limit concurrent tasks per agent
  - Add timeouts to all external calls
  - Implement proper connection pooling for SQLite

### Lower Priority Risks

#### 7. Research Goal Interpretation by LLM
**Risk:** Model misinterprets vague research goals or produces hallucinations.
- **Probability:** Medium
- **Impact:** Low - Inefficient task generation, not system-breaking
- **Mitigation:**
  - Provide clear prompt templates and examples
  - Validate LLM output before executing tasks
  - Log all prompts/responses for analysis
  - Gradually improve prompts based on failure cases

#### 8. Performance Bottlenecks in Game Simulation
**Risk:** Rust engine too slow for desired throughput.
- **Probability:** Low (Rust is fast)
- **Impact:** Medium - Training becomes impractical
- **Mitigation:**
  - Profile with `cargo flamegraph`
  - Use parallel simulation where possible
  - Cache common game states
  - Optimize hot paths first

#### 9. Third-party Crate Maintenance
**Risk:** Rust crates used become unmaintained or broken in new Rust versions.
- **Probability:** Low
- **Impact:** Medium - Build system breaks
- **Mitigation:**
  - Use only crates from crates.io with good maintenance history
  - Pin specific crate versions
  - Avoid alpha/beta crates in production

---

## Hardware Dependencies

### Target System
| Component | Specification | Purpose |
|-----------|--------------|---------|
| CPU | Ryzen 7 7800X3D (8 cores, 16 threads) | Parallel game simulation |
| GPU | NVIDIA RTX 4080 16GB | Optional PyTorch training |
| RAM | 32GB DDR5 | System memory + Python processes |
| Storage | NVMe SSD (recommended) | Fast disk I/O for data access |

### Alternative Configurations

**Minimal Setup:**
- CPU: Any modern quad-core processor
- GPU: None required (training not in Phase 1)
- RAM: 16GB minimum
- Storage: SATA SSD acceptable

**Overclocking Considerations:**
- 3D V-Cache on 7800X3D provides significant boost for simulation workloads
- RTX 4080's Ada Lovelace architecture supports efficient ML training
- System should have adequate cooling for sustained loads

---

## Software Dependencies

### Python Runtime
```
Platform: Linux (Ubuntu 22.04 LTS recommended)
Python: 3.12.x (from pyproject.toml)
Architecture: x86_64 (matches Ryzen CPU)
```

### Rust Runtime
```
Rust Toolchain: nightly or stable (check with rustup)
Target: x86_64-unknown-linux-gnu
MSRV Target: 1.70+ (for async runtime support)
```

### Node.js Runtime
```
Version: 18.x LTS (required by Next.js)
Platform: Linux
Use nvm to manage versions if needed
```

### Ollama Requirements
```
Binary: Linux x86_64 from official releases
Models: Downloaded locally, not network-dependent after startup
Memory: ~4GB per 7B parameter model in VRAM
```

### Database
```
SQLite: Built into Python standard library (no external install needed)
Configuration: Enable WAL mode in SQLAlchemy connection string
```

---

## API Dependencies

### External APIs
| API | Purpose | Rate Limit | Fallback |
|-----|---------|------------|----------|
| Ollama Local | LLM inference via localhost | None (local service) | Canned prompts/cache |
| GitHub API | CI/CD workflow triggers | 5000/hour | N/A (CI runs independently) |

### Internal APIs
All communication is local HTTP/TCP on the target machine:
- FastAPI backend → Ollama: `http://localhost:11434`
- React frontend → FastAPI: `http://localhost:8000`
- Backend processes ↔ SQLite: Filesystem + memory-mapped pages

---

## Network Considerations

### Local Deployment (Primary Use Case)
- **Ollama:** `http://localhost:11434`
- **FastAPI:** `http://localhost:8000`
- **Next.js Dashboard:** `http://localhost:3000` (optional port 3001)

### Containerized Deployment (Optional)
If Docker is used:
- Ollama in separate container with shared volume for models
- Environment variables for service discovery
- Port mappings for local access

---

## Dependency Management

### Python Dependencies
Use `pyproject.toml` with `poetry` or `uv`:
```toml
# pyproject.toml structure
[project]
name = "balatro-lab"
version = "0.1.0"
requires-python = ">=3.12"

[tool.poetry.dependencies]
fastapi = "^0.104.1"
uvicorn = {version = "^0.24.0", extras = ["standard"]}
sqlalchemy = "^2.0.23"
aiosqlite = "^0.19.0"
# ... etc
```

### Rust Dependencies
Pin versions in `engine/Cargo.toml`:
```toml
[dependencies]
serde = "1.0.*"
serde_json = "1.0.*"
# Always use ^ for patch version flexibility
```

---

## Failure Scenarios and Recovery

| Scenario | Detection | Recovery Action |
|----------|-----------|-----------------|
| Ollama service offline | Health check fails | Use fallback canned prompts, retry after backoff |
| Database connection lost | SQLAlchemy error | Reconnect pool, rollback active transaction |
| Agent task hangs | Timeout exceeded | Mark task as failed, queue for reprocessing |
| Game engine panic | Rust runtime error | Log stack trace, restart affected simulation worker |
| Dashboard API unavailable | 5xx responses | Queue renders on dashboard side, retry fetch |
| ML training OOM | PyTorch CUDA error | Reduce batch size, checkpoint to disk, resume |

---

## Monitoring and Alerting (Phase 3+)

### Metrics to Track
- API response time percentiles (p50, p95, p99)
- Ollama request latency and success rate
- Task queue depth and processing rate
- Memory usage (system + GPU)
- Database connection pool health
- Rust engine simulation throughput

### Logging Strategy
```
Level: INFO for production, DEBUG for development
Format: JSON structured logging with timestamps
Storage: Rolling files, max 100MB per file, keep last 10
```

---

## Version Compatibility Matrix

| Python Version | FastAPI | SQLAlchemy | Ollama Latest Model |
|----------------|---------|------------|---------------------|
| 3.12.x (target) | 0.104+ | 2.0+ | Any (LLM format stable) |
| 3.11.x | 0.104+ | 2.0+ | Any |
| 3.10.x | 0.100+ | 2.0+ | Llama 3.1+ |

Rust minimum version for engine: **1.70** (for tokio features)
Node.js minimum for Next.js: **18.x LTS**
