"""Legacy catalogue. Existing databases remain available through DATABASE_URL."""

import os
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    inspect,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

HOME = Path(os.getenv("LAB_HOME", "data")).resolve()
db_url = os.getenv("DATABASE_URL", f"sqlite+aiosqlite:///{HOME}/catalog.db")
if not db_url.startswith("sqlite+aiosqlite:///"):
    raise ValueError("Local SQLite required")
engine = create_async_engine(db_url)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


def now():
    return datetime.now(UTC)


class Base(DeclarativeBase):
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=now)
    status = Column(String, default="pending")


class Agent(Base):
    __tablename__ = "agents"
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)
    capabilities = Column(JSON)
    initial_prompt = Column(Text)
    status = Column(String, default="idle")
    updated_at = Column(DateTime, default=now, onupdate=now)


class Task(Base):
    __tablename__ = "tasks"
    title = Column(String, nullable=False)
    description = Column(Text)
    priority = Column(Integer)
    agent_id = Column(Integer, ForeignKey("agents.id"))
    estimated_duration_seconds = Column(Integer)
    completed_at = Column(DateTime)
    result_data = Column(Text)


class Experiment(Base):
    __tablename__ = "experiments"
    name = Column(String, nullable=False)
    goal = Column(Text, nullable=False)
    config = Column(Text)
    results = Column(Text)


class Benchmark(Base):
    __tablename__ = "benchmarks"
    name = Column(String, nullable=False)
    parameters = Column(JSON, nullable=False)
    score = Column(Float)
    details = Column("metadata", Text)


def migrate(conn):
    Base.metadata.create_all(conn)
    for table, column, kind in [
        ("tasks", "created_at", "DATETIME"),
        ("benchmarks", "status", "TEXT"),
    ]:
        if column not in {x["name"] for x in inspect(conn).get_columns(table)}:
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


async def init_db():
    HOME.mkdir(exist_ok=True, parents=True)
    async with engine.begin() as conn:
        await conn.run_sync(migrate)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
