"""An experiment is an isolated candidate. Commit a new incumbent only after review."""

import hashlib
import json
import subprocess
import sys
from importlib.metadata import version
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .evaluate import evaluate, qualification
from .ollama import ask
from .search import Program, Rule
from .store import ROOT, Spec, db, events, log
from .train import train


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hypothesis: str = Field(min_length=8, max_length=600)
    tool: Literal["compare", "train_and_compare"]
    samples: int = Field(ge=0, le=4)
    beam: int = Field(ge=1, le=4)
    reserve: int = Field(ge=0, le=12)
    rules: list[Rule] = Field(min_length=1, max_length=5)


class Review(BaseModel):
    conclusion: str = Field(min_length=5, max_length=1000)
    next_hypothesis: str = Field(min_length=5, max_length=600)


def history(key):
    with db() as c:
        return [
            json.loads(r[0])
            for r in c.execute(
                """select payload from events join jobs on job=jobs.id
        where kind='finding' and jobs.status='done' and json_extract(payload,'$.key')=? order by events.id desc limit 12""",
                (key,),
            )
        ]


def once(job, kind, fn):
    prev = events(job, kind, 1)
    if prev:
        return prev[0]["payload"]
    value = fn()
    log(job, kind, **value)
    return value


def regression(job):
    check = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_arena.py",
            "tests/test_research.py",
            "-q",
        ],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
        timeout=120,
    )
    log(
        job,
        "regression",
        passed=check.returncode == 0,
        output=(check.stdout + check.stderr)[-3000:],
    )
    check.check_returncode()


def provenance():
    files = [*sorted((ROOT / "src/balatro_lab").glob("*.py")), ROOT / "uv.lock"]
    return {
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "source": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "engine": version("jackdaw"),
        "torch": version("torch"),
        "python": sys.version,
        "qualified": qualification(),
    }


def run(job, spec):
    source = provenance()
    saved = once(job, "provenance", lambda: source)
    if source["source"] != saved["source"]:
        raise ValueError("Source changed since interruption. Start a fresh job.")
    key = f"{spec.objective}/{spec.deck}/{spec.stake}"
    memory = history(key)
    current = next((m for m in memory if m["retained"]), None)
    baseline = (
        Program.model_validate(current["program"]) if current else Program(samples=0)
    )
    candidate = Program()
    model = spec.model
    if model:
        records = events(model, "model", 1)
        if not records or records[0]["payload"]["objective"] != spec.objective:
            raise ValueError("Unknown or incompatible model")
        candidate = Program.model_validate(records[0]["payload"]["teacher"])
    if spec.kind == "train":
        baseline = candidate
        model = train(job, spec, candidate)
    if spec.kind == "cycle":
        docs = (ROOT / "docs/ARCHITECTURE.md").read_text()[:2200]
        prompt = f"""You are the local Balatro scientist. Propose one testable rule program for {key}.
Gold maximizes win probability through ante 8. Endless maximizes terminal ante. Compare paired development games only.
You can compare or train_and_compare a neural reranker. samples=0 is greedy, higher values average hypothetical draws. beam limits top play branches. reserve is dollars protected after first Joker. Write rules as conditional additive utilities. Positive weights encourage purchases or discards. Scaling means scaling jokers. Negative rental discourages rental purchases. Use a small targeted change. Do not claim a result.
Architecture: {docs}
Incumbent: {baseline.model_dump_json()}
Recent findings, newest first: {json.dumps(memory[:4])}"""
        plan = Proposal.model_validate(
            once(job, "proposal", lambda: ask(job, prompt, Proposal).model_dump())
        )
        candidate = Program(**plan.model_dump(exclude={"hypothesis", "tool"}))
        if candidate == baseline and plan.tool == "compare":
            raise ValueError("No policy change proposed")
        if plan.tool == "train_and_compare":
            model = train(job, spec, candidate)
        regression(job)
    if spec.kind == "final" and not model:
        candidate = baseline
        baseline = Program(samples=0)
    results = evaluate(job, spec, baseline, candidate, model)
    if spec.kind == "cycle":
        review = ask(
            job,
            f"""Review this {key} paired development trial and propose the next hypothesis.
Hypothesis: {plan.hypothesis}
Results: {json.dumps(results)}
Use the stated primary metric. A tie or non-significant change cannot establish superiority. Mention weaknesses. No held-out claim.""",
            Review,
        )
        # A network needs its own promotion protocol. Only rule programs are auto-retained.
        log(
            job,
            "finding",
            key=key,
            retained=bool(results["retain"] and not model),
            program=candidate.model_dump(),
            hypothesis=plan.hypothesis,
            model=model,
            results=results,
            **review.model_dump(),
        )


if __name__ == "__main__":
    run(int(sys.argv[1]), Spec.model_validate_json(sys.argv[2]))
