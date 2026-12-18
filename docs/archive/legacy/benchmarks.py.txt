"""Benchmark management endpoints."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.database import AsyncSessionLocal, Benchmark
from backend.models.schemas import (
    BenchmarkCreate,
    BenchmarkResponse,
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
async def list_benchmarks(db: AsyncSession = Depends(get_session)):
    """List all benchmarks."""
    stmt = select(Benchmark)
    benchmarks = await db.execute(stmt)
    return {"benchmarks": [dict(row._mapping) for row in benchmarks.scalars().all()]}


@router.post("/")
async def create_benchmark(benchmark_data: BenchmarkCreate, db: AsyncSession = Depends(get_session)):
    """Create a new benchmark."""
    now = datetime.utcnow()

    # Create new benchmark instance
    benchmark = Benchmark(
        id=None,
        name=benchmark_data.name,
        parameters=benchmark_data.parameters,
        score=None,
        metadata=benchmark_data.metadata,
        created_at=now,
    )

    # Add to database
    db.add(benchmark)
    await db.flush()
    benchmark.id = benchmark.id if benchmark.id else benchmark.id

    await db.refresh(benchmark)

    return benchmark


@router.get("/{benchmark_id}")
async def get_benchmark(
    benchmark_id: int,
    db: AsyncSession = Depends(get_session),
):
    """Get a specific benchmark."""
    stmt = select(Benchmark).where(Benchmark.id == benchmark_id)
    result = await db.execute(stmt)

    benchmark = result.scalar_one_or_none()
    if not benchmark:
        raise HTTPException(status_code=404, detail="Benchmark not found")

    return benchmark


@router.put("/{benchmark_id}")
async def update_benchmark(
    benchmark_id: int,
    benchmark_data: BenchmarkCreate,
    db: AsyncSession = Depends(get_session),
):
    """Update a benchmark."""
    # Check if benchmark exists
    stmt = select(Benchmark).where(Benchmark.id == benchmark_id)
    result = await db.execute(stmt)

    benchmark = result.scalar_one_or_none()
    if not benchmark:
        raise HTTPException(status_code=404, detail="Benchmark not found")

    # Update fields
    update_data = benchmark_data.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        setattr(benchmark, field, value)

    await db.commit()
    await db.refresh(benchmark)

    return benchmark


@router.patch("/{benchmark_id}/run")
async def run_benchmark(
    benchmark_id: int,
    db: AsyncSession = Depends(get_session),
):
    """Run a benchmark."""
    stmt = select(Benchmark).where(Benchmark.id == benchmark_id)
    result = await db.execute(stmt)

    benchmark = result.scalar_one_or_none()
    if not benchmark:
        raise HTTPException(status_code=404, detail="Benchmark not found")

    # Mark as running
    update_stmt = update(Benchmark).where(Benchmark.id == benchmark_id).values(
        status="running",
        updated_at=datetime.utcnow(),
    )
    await db.execute(update_stmt)

    return {"message": f"Benchmark {benchmark_id} started"}


@router.patch("/{benchmark_id}/complete")
async def complete_benchmark(
    benchmark_id: int,
    score: float,
    metadata: str = "",
    db: AsyncSession = Depends(get_session),
):
    """Mark a benchmark as completed with results."""
    stmt = select(Benchmark).where(Benchmark.id == benchmark_id)
    result = await db.execute(stmt)

    benchmark = result.scalar_one_or_none()
    if not benchmark:
        raise HTTPException(status_code=404, detail="Benchmark not found")

    # Complete the benchmark
    update_stmt = update(Benchmark).where(Benchmark.id == benchmark_id).values(
        score=score,
        metadata=metadata,
        status="completed",
        updated_at=datetime.utcnow(),
    )
    await db.execute(update_stmt)

    return {"message": f"Benchmark {benchmark_id} completed with score {score}"}


@router.delete("/{benchmark_id}")
async def delete_benchmark(benchmark_id: int, db: AsyncSession = Depends(get_session)):
    """Delete a benchmark."""
    stmt = select(Benchmark).where(Benchmark.id == benchmark_id)
    result = await db.execute(stmt)

    benchmark = result.scalar_one_or_none()
    if not benchmark:
        raise HTTPException(status_code=404, detail="Benchmark not found")

    await db.delete(benchmark)
    await db.commit()

    return {"message": f"Benchmark {benchmark_id} deleted"}
