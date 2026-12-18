"""Experiment management endpoints."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.database import AsyncSessionLocal, Experiment
from backend.models.schemas import (
    ExperimentCreate,
    ExperimentResponse,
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
async def list_experiments(db: AsyncSession = Depends(get_session)):
    """List all experiments."""
    stmt = select(Experiment)
    experiments = await db.execute(stmt)
    return {"experiments": [dict(row._mapping) for row in experiments.scalars().all()]}


@router.post("/")
async def create_experiment(experiment_data: ExperimentCreate, db: AsyncSession = Depends(get_session)):
    """Create a new experiment."""
    now = datetime.utcnow()
    
    # Create new experiment instance
    experiment = Experiment(
        id=None,
        name=experiment_data.name,
        goal=experiment_data.goal,
        config=experiment_data.config,
        status="planning",
        results=None,
        created_at=now,
    )
    
    # Add to database
    db.add(experiment)
    await db.flush()
    experiment.id = experiment.id if experiment.id else experiment.id
    
    await db.refresh(experiment)
    
    return experiment


@router.get("/{experiment_id}")
async def get_experiment(
    experiment_id: int,
    db: AsyncSession = Depends(get_session),
):
    """Get a specific experiment."""
    stmt = select(Experiment).where(Experiment.id == experiment_id)
    result = await db.execute(stmt)
    
    experiment = result.scalar_one_or_none()
    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")
    
    return experiment


@router.put("/{experiment_id}")
async def update_experiment(
    experiment_id: int,
    experiment_data: ExperimentCreate,
    db: AsyncSession = Depends(get_session),
):
    """Update an experiment."""
    # Check if experiment exists
    stmt = select(Experiment).where(Experiment.id == experiment_id)
    result = await db.execute(stmt)
    
    experiment = result.scalar_one_or_none()
    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")
    
    # Update fields
    update_data = experiment_data.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        setattr(experiment, field, value)
    
    await db.commit()
    await db.refresh(experiment)
    
    return experiment


@router.patch("/{experiment_id}/run")
async def start_experiment(
    experiment_id: int,
    db: AsyncSession = Depends(get_session),
):
    """Start running an experiment."""
    stmt = select(Experiment).where(Experiment.id == experiment_id)
    result = await db.execute(stmt)
    
    experiment = result.scalar_one_or_none()
    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")
    
    # Start the experiment
    update_stmt = update(Experiment).where(Experiment.id == experiment_id).values(
        status="running",
        updated_at=datetime.utcnow(),
    )
    await db.execute(update_stmt)
    
    return {"message": f"Experiment {experiment_id} started"}


@router.patch("/{experiment_id}/complete")
async def complete_experiment(
    experiment_id: int,
    results: str,
    db: AsyncSession = Depends(get_session),
):
    """Mark an experiment as completed."""
    stmt = select(Experiment).where(Experiment.id == experiment_id)
    result = await db.execute(stmt)
    
    experiment = result.scalar_one_or_none()
    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")
    
    update_stmt = update(Experiment).where(Experiment.id == experiment_id).values(
        status="completed",
        results=results,
        updated_at=datetime.utcnow(),
    )
    await db.execute(update_stmt)
    
    return {"message": f"Experiment {experiment_id} completed"}


@router.delete("/{experiment_id}")
async def delete_experiment(experiment_id: int, db: AsyncSession = Depends(get_session)):
    """Delete an experiment."""
    stmt = select(Experiment).where(Experiment.id == experiment_id)
    result = await db.execute(stmt)
    
    experiment = result.scalar_one_or_none()
    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")
    
    await db.delete(experiment)
    await db.commit()
    
    return {"message": f"Experiment {experiment_id} deleted"}
