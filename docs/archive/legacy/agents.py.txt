"""Agent management endpoints."""


from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.database import get_db, Agent
from backend.models.schemas import (
    AgentBase,
    AgentCreate,
    AgentUpdate,
)

router = APIRouter()


@router.get("/")
async def list_agents(db: AsyncSession = Depends(get_db)):
    """List all agents."""
    agents = await db.execute(select(Agent))
    return {"agents": [dict(row._mapping) for row in agents.scalars().all()]}


@router.post("/")
async def create_agent(
    agent_data: AgentCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a new agent."""
    
    # Create new agent instance
    agent = AgentBase(**agent_data.model_dump())
    
    # Add to database
    db.add(agent)
    await db.flush()
    await db.refresh(agent)
    
    return agent


@router.get("/{agent_id}")
async def get_agent(
    agent_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Get a specific agent."""
    
    stmt = select(Agent).where(Agent.id == agent_id)
    result = await db.execute(stmt)
    
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Agent not found")
    
    return dict(result._mapping)


@router.put("/{agent_id}")
async def update_agent(
    agent_id: int,
    agent_data: AgentUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update an agent."""
    
    stmt = select(Agent).where(Agent.id == agent_id)
    result = await db.execute(stmt)
    
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Agent not found")
    
    agent = result.scalar_one()
    
    # Update fields
    for field, value in agent_data.model_dump(exclude_unset=True).items():
        setattr(agent, field, value)
    
    await db.commit()
    await db.refresh(agent)
    
    return agent
