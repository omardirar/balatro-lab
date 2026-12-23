"""Supervised workstation exercises. Only used in a fresh, private probe ledger."""

import json
import time

from . import autonomy, competition, evaluate, incumbent, records, store, train, worker
from .containment import invoke
from .search import Program


def audit(c):
    if (
        c.execute(
            "select count(*) from jobs where status in ('running','queued')"
        ).fetchone()[0]
        > 1
    ):
        raise RuntimeError("Duplicate work in isolated trial")
    if c.execute(
        "select 1 from jobs j where not (" + records.DEVELOPMENT + ")"
    ).fetchone():
        raise RuntimeError("Unexpected qualification in development trial")
    count = 0
    for (
        row
    ) in c.execute("""select j.id,j.spec,j.status,e.payload from jobs j join events e
                            on e.job=j.id where e.kind='promotion'"""):
        job = row["id"]
        spec = store.Spec.model_validate_json(row["spec"])
        promotion = json.loads(row["payload"])
        plan = incumbent.latest(c, job, "gate_plan")
        pair = incumbent.latest(c, job, "pair_manifest")
        if not (
            row["status"] == "done"
            and promotion.get("pair") == pair.get("id")
            and incumbent.latest(c, job, "gate_decision").get("eligible")
            and incumbent.latest(c, job, "regression").get("passed")
            and all(
                incumbent.latest(c, job, "gate_" + stage).get("passed")
                for stage in ("feasibility", "comparison", "confirmation", "transfer")
            )
            and incumbent.verified(c, job, spec, plan, pair, promotion["previous"])
        ):
            raise RuntimeError(f"Promotion evidence missing for job {job}")
        count += 1
    return count


def require_probe():
    if (
        not store.HOME.name.startswith("probe-")
        or store.HOME.parent != store.ROOT / "data"
    ):
        raise RuntimeError("Requires a separate diagnostic ledger")


def soak(hours):
    require_probe()
    if not 1 <= hours <= 168:
        raise ValueError("Choose between one hour and one week")
    start = time.time()
    until = time.monotonic() + 3600 * hours
    autonomy.control("start")
    autonomy.control("start")

    def boundary():
        with store.read() as c:
            state = autonomy.session(c)
            if state["mode"] != "running":
                raise RuntimeError("Trial paused. " + str(state["error"]))
            if time.monotonic() < until:
                return False
            # Drain retries and the last new player's monitoring obligation first.
            if c.execute(
                "select 1 from jobs where status in ('running','queued')"
            ).fetchone():
                return False
        with store.db() as c:
            return not incumbent.pending_watch(c)

    try:
        worker.main(boundary=boundary)
    finally:
        autonomy.control("stop")
        autonomy.control("stop")
    with store.read() as c:
        count = audit(c)
        report = records.recap(c, start)
        elapsed = (time.time() - start) / 3600
        report.update(
            duration_hours=elapsed,
            verified_promotions=count,
            measurements_per_hour=report["measured"] / elapsed,
        )
        if not report["measured"]:
            raise RuntimeError("Trial produced no measured results")
        if c.execute("pragma integrity_check(1)").fetchone()[0] != "ok":
            raise RuntimeError("Trial ledger integrity check failed")
    (store.HOME / "soak.json").write_text(json.dumps(report, indent=2))
    print("Completed workstation trial", json.dumps(report), flush=True)


def profile():
    """Compare only matched inputs and include isolation and replay in elapsed time."""
    require_probe()
    from .artifacts import read_verified

    output = {"simulation": [], "fit": []}
    seeds = evaluate.seeds("development", 12)
    reference = None
    for workers in (1, 3, 6):
        spec = store.Spec(kind="benchmark", games=len(seeds), workers=workers)
        start = time.monotonic()
        games = [
            r
            for r, _ in evaluate.batch(
                spec, [(spec, s, Program(), None, False) for s in seeds]
            )
        ]
        seconds = time.monotonic() - start
        tapes = competition.digest([g["actions"] for g in games])
        if len(games) != len(seeds) or (reference and tapes != reference):
            raise RuntimeError("Worker count changed verified trajectories")
        reference = tapes
        output["simulation"].append(
            {
                "workers": workers,
                "seconds": seconds,
                "games_per_second": len(games) / seconds,
                "tapes": tapes,
            }
        )
    # Reuse the same isolated diagnostic training data, never a qualification set.
    event = store.events(kind="dataset", limit=1)[0]
    rows = train.validate_rows(
        json.loads(
            read_verified(store.HOME, event["job"], event["payload"], model=False)
        )
    )
    for device in ("cpu", "cuda"):
        spec = store.Spec(kind="train", device=device, epochs=5)
        start = time.monotonic()
        last = None
        for entry in invoke(
            "fit",
            {"rows": rows, "spec": spec.model_dump(), "start": 0, "saved": None},
            gpu=device == "cuda",
        ):
            last = entry
        if not last or last["epoch"] != spec.epochs or last["device"] != device:
            raise RuntimeError("Incomplete matched fit")
        output["fit"].append(
            {
                "device": device,
                "seconds": time.monotonic() - start,
                "policy": last["policy"],
                "value": last["value"],
                "examples": len(rows),
            }
        )
    (store.HOME / "profile.json").write_text(json.dumps(output, indent=2))
    print("Matched workstation measurements", json.dumps(output), flush=True)


if __name__ == "__main__":
    import argparse

    from .diagnostics import check

    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--profile", action="store_true")
    option.add_argument(
        "--soak-hours", type=int, choices=range(1, 169), metavar="HOURS"
    )
    args = parser.parse_args()
    require_probe()
    check()
    if args.profile:
        profile()
    else:
        soak(args.soak_hours)
