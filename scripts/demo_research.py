"""Run with .venv/bin/python scripts/demo_research.py on a qualified lab."""

import os
import shutil
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
home = Path(tempfile.mkdtemp(prefix="demo-", dir=root / "data"))
os.environ["LAB_HOME"] = str(home)
from balatro_lab import store, worker

for f in (root / "data").glob("qualified-*.json"):
    shutil.copy(f, home)
print(home, flush=True)
store.init()
spec = store.Spec(kind="prototype", games=24, retries=0)
job = store.submit(spec)
store.log(
    job,
    "direction",
    question="Can sortedcontainers SortedList beat Python sorted for stable top-eight selection over legal scores in search.plays? Use ranking, dependency sortedcontainers, read docs sortedcontainers/sortedlist.html and python/functions.html and PyPI sortedcontainers. Inspect search.py plays preview_play.",
    direction="Candidate selection throughput",
    rationale="Exact tactical preview enumeration generates hundreds of candidates. Check before changing the selection algorithm.",
    spec=spec.model_dump(),
)
worker.main(once=True)
for event in reversed(store.events(job)):
    if event["kind"] in (
        "study_design",
        "implementation",
        "study_result",
        "study_review",
        "failed",
        "trial_error",
    ):
        print(event["kind"], event["payload"])
if not store.events(job, "study_review") or store.events(job, "study_result")[0][
    "payload"
].get("failed"):
    raise RuntimeError("Study incomplete")
