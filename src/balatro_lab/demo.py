"""Live research acceptance exercise in a fresh, separate ledger."""

import subprocess
import sys

from . import store, worker


def demonstrate():
    if (
        not store.HOME.name.startswith(("demo-", "probe-"))
        or (store.HOME / "research.db").exists()
    ):
        raise ValueError("Use a fresh demonstration ledger")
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

    subprocess.run([sys.executable, "-IB", "-m", "balatro_lab.demo"], check=True)


if __name__ == "__main__":
    from . import autonomy, library

    if not store.HOME.name.startswith(("demo-", "probe-")):
        raise ValueError("Only demonstration ledgers")
    hits = library.search("SortedList study_review")
    source = store.events(1, "retrieval")[0]["payload"]["source"]
    if not any("search.py:" in h["ref"] for h in source):
        raise RuntimeError("Source inspection missing")
    if not any(h["category"] == "study_review" for h in hits):
        raise RuntimeError("Review retrieval failed")
    if not any(
        e["payload"].get("url", "").startswith("https://grantjenks.com/")
        for e in store.events(1, "source_read")
    ):
        raise RuntimeError("Documentation unavailable")
    if not store.events(1, "dependency") or not store.events(1, "branch_0"):
        raise RuntimeError("Missing branch or pinned environment")
    print("Restored evidence", [h["ref"] for h in hits])
    with store.read() as conn:
        prior = autonomy.session(conn)
    print("Independent next plan", autonomy.pick(prior).model_dump())
