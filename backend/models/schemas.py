"""Pydantic schemas for request/response validation."""

from datetime import datetime

from pydantic import BaseModel, Field

# ============== Agent Models ==============


class AgentBase(BaseModel):
    name: str = Field(..., description="Unique agent identifier")
    type: str = Field(..., description="Agent type (e.g., 'strategist', 'analyzer')")
    capabilities: list[str] = Field(default_factory=list)


class AgentCreate(AgentBase):
    initial_prompt: str | None = None


class AgentUpdate(BaseModel):
    name: str | None = None
    type: str | None = None
    capabilities: list[str] | None = None
    status: str | None = None  # 'active', 'idle', 'busy'


class AgentResponse(AgentBase):
    id: int
    created_at: datetime
    updated_at: datetime
    status: str = "idle"

    class Config:
        from_attributes = True


# ============== Task Models ==============


class TaskBase(BaseModel):
    title: str = Field(..., description="Task title")
    description: str | None = None
    priority: int = Field(
        default=1, ge=0, le=5, description="Priority 0-5, higher is more urgent"
    )
    status: str = Field(
        default="pending", pattern="^(pending|running|completed|failed)$"
    )


class TaskCreate(TaskBase):
    agent_id: int | None = None  # Can be assigned later by orchestrator
    estimated_duration_seconds: int | None = None


class TaskUpdate(BaseModel):
    status: str | None = None
    result_data: str | None = None  # JSON string of task results


class TaskResponse(TaskBase):
    id: int
    created_at: datetime
    completed_at: datetime | None = None
    agent_id: int | None = None
    result_data: str | None = None

    class Config:
        from_attributes = True


# ============== Experiment Models ==============


class ExperimentBase(BaseModel):
    name: str = Field(..., description="Experiment identifier")
    goal: str = Field(..., description="Research goal or hypothesis")


class ExperimentCreate(ExperimentBase):
    config: str | None = None  # JSON string of experiment configuration


class ExperimentResponse(ExperimentBase):
    id: int
    created_at: datetime
    status: str = "planning"
    results: str | None = None  # Will store JSON or path to results

    class Config:
        from_attributes = True


# ============== Benchmark Models ==============


class BenchmarkBase(BaseModel):
    name: str = Field(..., description="Benchmark identifier")
    parameters: dict = Field(default_factory=dict)


class BenchmarkCreate(BenchmarkBase):
    pass


class BenchmarkUpdate(BaseModel):
    score: float | None = None
    metadata: str | None = None  # JSON string of additional results


class BenchmarkResponse(BenchmarkBase):
    id: int
    created_at: datetime
    score: float | None = None
    metadata: str | None = None  # JSON string of additional results

    class Config:
        from_attributes = True
