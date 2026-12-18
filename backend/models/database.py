"""Database configuration and connection handling."""

import os

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Get database URL from environment or use default
db_url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///backend/balatro_lab.db")

# Create async engine for SQLite
engine = create_async_engine(
    db_url,
    connect_args={"check_same_thread": False},  # Allow multiple threads in SQLite
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
)

# Create sync wrapper for convenience (used by some SQLAlchemy features)
sync_engine = create_engine(
    db_url.replace("sqlite+aiosqlite://", "sqlite://"),
    connect_args={"check_same_thread": False},
    pool_size=5,
    max_overflow=10,
)

# Create base for declarative models
class Base(DeclarativeBase):
    pass


# ============== SQLAlchemy ORM Models ==============

class Agent(Base):
    """Represents an AI agent in the system."""
    __tablename__ = "agents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    type = Column(String(100), nullable=False)
    capabilities = Column(Text, nullable=True)  # JSON array string
    initial_prompt = Column(Text, nullable=True)
    status = Column(String(50), default="idle")
    created_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__: dict[str, bool] = {"sqlite_autoincrement": True}


class Task(Base):
    """Represents a research task."""
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    priority = Column(Integer, default=0)
    status = Column(String(50), default="pending")
    agent_id = Column(Integer, ForeignKey("agents.id"), nullable=True)
    estimated_duration_seconds = Column(Integer, nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    result_data = Column(Text, nullable=True)

    __table_args__: dict[str, bool] = {"sqlite_autoincrement": True}


class Experiment(Base):
    """Represents a research experiment."""
    __tablename__ = "experiments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    goal = Column(Text, nullable=False)
    config = Column(Text, nullable=True)  # JSON string
    status = Column(String(50), default="planning")
    results = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__: dict[str, bool] = {"sqlite_autoincrement": True}


class Benchmark(Base):
    """Represents a benchmark configuration."""
    __tablename__ = "benchmarks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    parameters = Column(Text, nullable=False)  # JSON string
    score = Column(Float, nullable=True)
    metadata = Column(Text, nullable=True)  # JSON string
    created_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = {"sqlite_autoincrement": True}


async def init_db():
    """Initialize database tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_connection():
    """Get a database connection context manager."""
    from sqlalchemy.ext.asyncio import AsyncContextManager
    
    return AsyncContextManager(engine)


# Async session factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    class_=AsyncSession,
)

SyncSessionLocal = sessionmaker(
    bind=sync_engine,
    autocommit=False,
    autoflush=False,
    class_=sessionmaker,
)


async def get_db():
    """Dependency function for getting database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            pass


__all__ = [
    "Agent",
    "AsyncSessionLocal",
    "Base",
    "Benchmark",
    "Experiment",
    "Task",
    "engine",
    "get_db",
    "init_db",
    "sync_engine",
]
