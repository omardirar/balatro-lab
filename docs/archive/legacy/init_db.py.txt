#!/usr/bin/env python3
"""Database initialization script with sample data."""

import asyncio
import sys
from json import dumps as json_dumps
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from sqlalchemy import text

from backend.models.database import (
    Agent,
    Base,
    Benchmark,
    Experiment,
    Task,
    engine,
    init_db,
)


async def create_sample_data():
    """Create sample agents, tasks, and experiments."""
    
    # Sample AI Agents
    sample_agents = [
        Agent(
            name="Strategy Explorer",
            type="reinforcement_learning",
            capabilities=json_dumps(['tree_search', 'policy_optimization', 'reward_shaping']),
            initial_prompt="You are an expert Balatro strategy explainer. Focus on card synergies, multiplier combinations, and risk-reward tradeoffs."
        ),
        Agent(
            name="Pattern Recognizer",
            type="pattern_matching",
            capabilities=json_dumps(['hand_evaluation', 'deck_construction', 'opponent_tracking']),
            initial_prompt="Analyze hand patterns, identify multipliers, and suggest optimal card plays based on current game state."
        ),
        Agent(
            name="Simulator Runner",
            type="system",
            capabilities=json_dumps(['game_simulation', 'statistical_analysis', 'ab_testing']),
            initial_prompt="Run deterministic simulations to test strategies and collect performance statistics."
        )
    ]
    
    # Sample Tasks
    sample_tasks = [
        Task(
            title="Analyze Joker Combinations",
            description="Evaluate all possible joker combinations for maximum multiplier efficiency",
            priority=1,
            status="pending",
            estimated_duration_seconds=3600
        ),
        Task(
            title="Deck Construction Optimization",
            description="Find optimal deck compositions for different score targets",
            priority=2,
            status="pending",
            estimated_duration_seconds=7200
        )
    ]
    
    # Sample Experiments
    sample_experiments = [
        Experiment(
            name="joker_synergy_study",
            goal="Discover unexpected joker interactions that boost multipliers",
            config='{"jokers": ["crazy_eddie", "gilded_chips"], "rounds": 100}',
            status="planning"
        ),
        Experiment(
            name="deck_density_test",
            goal="Compare sparse vs dense deck strategies for score efficiency",
            config='{"deck_sizes": [32, 46, 52], "scoring_targets": [10, 25]}'
        )
    ]
    
    # Sample Benchmarks
    sample_benchmarks = [
        Benchmark(
            name="base_ace",
            parameters='{"hand": ["ace_spade"], "goal": "understand_multiplier"}',
            metadata='{"description": "Starting point for strategy exploration"}'
        ),
        Benchmark(
            name="round_1_challenge",
            parameters='{"scoring_target": 10, "rounds": 3}'
        )
    ]
    
    # Create tables if not exists
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        print("✓ Database tables created")
    
    # Insert sample data
    async with engine.begin() as conn:
        # Insert agents
        for agent in sample_agents:
            await conn.execute(
                text("INSERT INTO agents (name, type, capabilities, initial_prompt, status) "
                      "VALUES (:name, :type, :capabilities, :initial_prompt, :status)"),
                {
                    "name": agent.name,
                    "type": agent.type,
                    "capabilities": agent.capabilities,
                    "initial_prompt": agent.initial_prompt or "",
                    "status": "idle"
                }
            )
        print(f"✓ Inserted {len(sample_agents)} sample agents")
        
        # Insert tasks
        for task in sample_tasks:
            await conn.execute(
                text("INSERT INTO tasks (title, description, priority, status, estimated_duration_seconds) "
                     "VALUES (:title, :description, :priority, :status, :estimated_duration_seconds)"),
                {
                    "title": task.title,
                    "description": task.description or "",
                    "priority": task.priority,
                    "status": task.status,
                    "estimated_duration_seconds": task.estimated_duration_seconds
                }
            )
        print(f"✓ Inserted {len(sample_tasks)} sample tasks")
        
        # Insert experiments
        for exp in sample_experiments:
            await conn.execute(
                text("INSERT INTO experiments (name, goal, config, status) "
                     "VALUES (:name, :goal, :config, :status)"),
                {
                    "name": exp.name,
                    "goal": exp.goal,
                    "config": exp.config or "{}",
                    "status": exp.status
                }
            )
        print(f"✓ Inserted {len(sample_experiments)} sample experiments")
        
        # Insert benchmarks
        for bench in sample_benchmarks:
            await conn.execute(
                text("INSERT INTO benchmarks (name, parameters, metadata) "
                     "VALUES (:name, :parameters, :metadata)"),
                {
                    "name": bench.name,
                    "parameters": bench.parameters or "{}",
                    "metadata": bench.metadata or "{}"
                }
            )
        print(f"✓ Inserted {len(sample_benchmarks)} sample benchmarks")
    
    print("\n" + "="*50)
    print("Database initialization complete!")
    print("="*50)


async def main():
    """Main entry point."""
    try:
        await init_db()
        await create_sample_data()
        print("\n✅ All operations completed successfully!")
    except Exception as e:
        print(f"\n❌ Error during initialization: {e}")
        raise


if __name__ == "__main__":
    asyncio.run(main())
