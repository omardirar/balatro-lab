"""Keep manual research records separate from executable jobs."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from backend.models.database import Agent, Task, Experiment, Benchmark, get_db, now
from backend.models.schemas import (
    AgentCreate,
    TaskCreate,
    ExperimentCreate,
    BenchmarkCreate,
    AgentUpdate,
    TaskUpdate,
)

router = APIRouter()


async def find(db, model, key):
    obj = await db.get(model, key)
    if not obj:
        raise HTTPException(404, "Unknown record")
    return obj


def routes(model, schema, name):
    path = "/" + name

    @router.get(path + "/")
    async def listing(db=Depends(get_db)):
        return {name: (await db.scalars(select(model).order_by(model.id))).all()}

    @router.get(path + "/{key}")
    async def detail(key: int, db=Depends(get_db)):
        return await find(db, model, key)

    @router.post(path + "/")
    async def create(body: schema, db=Depends(get_db)):
        if model is Task and body.agent_id is not None:
            await find(db, Agent, body.agent_id)
        obj = model(**body.model_dump())
        db.add(obj)
        await db.commit()
        await db.refresh(obj)
        return obj


for args in [
    (Agent, AgentCreate, "agents"),
    (Task, TaskCreate, "tasks"),
    (Experiment, ExperimentCreate, "experiments"),
    (Benchmark, BenchmarkCreate, "benchmarks"),
]:
    routes(*args)


@router.put("/agents/{key}")
async def edit(key: int, body: AgentUpdate, db=Depends(get_db)):
    obj = await find(db, Agent, key)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(obj, k, v)
    await db.commit()
    await db.refresh(obj)
    return obj


@router.put("/tasks/{key}")
async def update(key: int, body: TaskUpdate, db=Depends(get_db)):
    obj = await find(db, Task, key)
    if obj.status in ("completed", "failed"):
        raise HTTPException(409, "Finalized")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(obj, k, v)
    if obj.status == "completed":
        obj.completed_at = now()
    await db.commit()
    await db.refresh(obj)
    return obj


@router.patch("/tasks/{key}/assign-agent")
async def assign(key: int, agent_id: int, db=Depends(get_db)):
    obj = await find(db, Task, key)
    if obj.status != "pending":
        raise HTTPException(409, "Already assigned")
    await find(db, Agent, agent_id)
    obj.agent_id = agent_id
    obj.status = "running"
    await db.commit()
    await db.refresh(obj)
    return obj


@router.patch("/tasks/{key}/complete")
async def complete(key: int, result_data: str, db=Depends(get_db)):
    return await update(
        key, TaskUpdate(status="completed", result_data=result_data), db
    )
