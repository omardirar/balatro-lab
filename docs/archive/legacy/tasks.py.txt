"""Task management endpoints."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.database import AsyncSessionLocal, Task
from backend.models.schemas import (
    TaskCreate,
    TaskResponse,
    TaskUpdate,
)

router = APIRouter()


async def get_session():
    """Get database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            pass


@router.get("/")
async def list_tasks(db: AsyncSession = Depends(get_session)):
    """List all tasks."""
    stmt = select(Task)
    tasks = await db.execute(stmt)
    return {"tasks": [dict(row._mapping) for row in tasks.scalars().all()]}


@router.post("/")
async def create_task(task_data: TaskCreate, db: AsyncSession = Depends(get_session)):
    """Create a new task."""
    # Create new task instance
    now = datetime.utcnow()
    task = TaskResponse(
        id=None,  # Will be set after insert
        title=task_data.title,
        description=task_data.description,
        priority=task_data.priority,
        status=task_data.status,
        agent_id=task_data.agent_id,
        estimated_duration_seconds=task_data.estimated_duration_seconds,
        created_at=now,
    )
    
    # Add to database
    db.add(task)
    await db.flush()
    task.id = task.id if task.id else task.id  # SQLAlchemy will set this
    
    await db.refresh(task)
    
    return task


@router.get("/{task_id}")
async def get_task(task_id: int, db: AsyncSession = Depends(get_session)):
    """Get a specific task."""
    stmt = select(Task).where(Task.id == task_id)
    result = await db.execute(stmt)
    
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    
    return task


@router.put("/{task_id}")
async def update_task(task_id: int, task_data: TaskUpdate, db: AsyncSession = Depends(get_session)):
    """Update a task."""
    # Check if task exists
    stmt = select(Task).where(Task.id == task_id)
    result = await db.execute(stmt)
    
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    
    # Update fields
    update_data = task_data.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        if field == "result_data":
            setattr(task, field, value)
        elif field == "completed_at" and value is not None:
            setattr(task, field, datetime.fromisoformat(value))
        else:
            setattr(task, field, value)
    
    await db.commit()
    await db.refresh(task)
    
    return task


@router.patch("/{task_id}/assign-agent")
async def assign_agent_to_task(
    task_id: int,
    agent_id: int,
    db: AsyncSession = Depends(get_session),
):
    """Assign an agent to a task."""
    stmt = select(Task).where(Task.id == task_id)
    result = await db.execute(stmt)
    
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    
    # Update task with agent assignment
    update_stmt = update(Task).where(Task.id == task_id).values(
        agent_id=agent_id,
        status="running",
        updated_at=datetime.utcnow(),
    )
    await db.execute(update_stmt)
    
    return {"message": f"Task {task_id} assigned to agent {agent_id}"}


@router.patch("/{task_id}/complete")
async def complete_task(
    task_id: int,
    result_data: str,
    db: AsyncSession = Depends(get_session),
):
    """Mark a task as completed."""
    stmt = select(TaskResponse).where(TaskResponse.id == task_id)
    result = await db.execute(stmt)
    
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    
    # Update task completion
    update_stmt = update(TaskResponse).where(TaskResponse.id == task_id).values(
        status="completed",
        completed_at=datetime.utcnow().isoformat(),
        result_data=result_data,
        updated_at=datetime.utcnow(),
    )
    await db.execute(update_stmt)
    
    return {"message": f"Task {task_id} marked as completed"}


@router.delete("/{task_id}")
async def delete_task(task_id: int, db: AsyncSession = Depends(get_session)):
    """Delete a task."""
    stmt = select(TaskResponse).where(TaskResponse.id == task_id)
    result = await db.execute(stmt)
    
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    
    await db.delete(task)
    await db.commit()
    
    return {"message": f"Task {task_id} deleted"}
