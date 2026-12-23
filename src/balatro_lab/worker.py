"""Only one local coordinator. A process group bounds and isolates each trial."""

import fcntl
import logging
import os
import resource
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import psutil

from . import autonomy, incumbent, library, notebook
from .health import Monitor
from .store import HOME, ROOT, Spec, claim, db, enqueue, fail, init, record, recover


def schedule(spec):
    with db() as c:
        if (
            spec
            and c.execute("select mode from research_session").fetchone()[0]
            != "stopped"
        ):
            raise ValueError(
                "Stop autonomous research before setting a legacy schedule"
            )
        c.execute(
            "update control set schedule=?", (spec.model_dump_json() if spec else None,)
        )
        record(c, None, "schedule", spec.model_dump() if spec else {})


def refill():
    with db() as c:
        active = c.execute(
            "select 1 from jobs where status in ('queued','running')"
        ).fetchone()
        schedule = c.execute("select schedule from control").fetchone()[0]
        if schedule and not active:
            spec = Spec.model_validate_json(schedule)
            last = c.execute(
                "select max(created) from events where kind in ('done','failed','cancelled','schedule')"
            ).fetchone()[0]
            if time.time() >= (last or 0) + spec.delay:
                try:
                    enqueue(c, spec.model_copy(update={"delay": 0}))
                except ValueError as exc:
                    record(c, None, "paused", {"error": str(exc)})
                    c.execute("update control set schedule=null")


def reap_sandboxes():
    """Private PID 1 adopts Bubblewrap grandchildren after their launcher exits.
    Wait only for exited direct children, while no managed subprocess is outstanding.
    """
    if os.getpid() != 1:
        return
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return
        if not pid:
            return


def continue_stage(c, job):
    """A long validated run may span at most six worker slices."""
    count = c.execute(
        "select count(*) from events where job=? and kind='continuation'", (job,)
    ).fetchone()[0]
    new = c.execute(
        """select count(*) from events where job=? and kind in
        ('validation_game','selfplay','study_game','game','checkpoint')
        and id>(select coalesce(max(id),0) from events where job=? and kind='running')""",
        (job, job),
    ).fetchone()[0]
    if count >= 5 or not new:
        return False
    record(c, job, "continuation", {"slice": count + 1, "verified_records": new})
    c.execute("update jobs set status='queued',due=? where id=?", (time.time(), job))
    return True


def allocation(c, job, seconds):
    """Assign elapsed time once, splitting mandatory validation from discovery."""
    direction = incumbent.latest(c, job, "direction")
    if incumbent.latest(c, job, "watch") or direction.get("operation") == "replicate":
        return {"validation": seconds}
    if not direction:
        return {}
    start = time.time() - seconds
    first = c.execute(
        "select min(created) from events where job=? and kind='gate_progress'", (job,)
    ).fetchone()[0]
    end = c.execute(
        "select max(created) from events where job=? and kind='gate_decision'", (job,)
    ).fetchone()[0]
    validation = (
        0
        if not first
        else max(0, min(seconds, (end or time.time()) - max(first, start)))
    )
    group = (
        "diagnostics"
        if direction.get("stage") in ("ablation", "generalisation")
        or direction.get("family") in ("runtime", "evaluation", "transfer")
        else "discovery"
    )
    return {"validation": validation, group: seconds - validation}


def run_one(job, spec, monitor=None):
    path = HOME / f"worker-{job}.log"
    started = time.monotonic()
    error = None
    peak = 0
    gpu_peak = 0
    gpu_use = []
    last_progress = started
    last_event = 0
    cancelled = False
    disk_start = psutil.disk_usage(HOME).free
    consumed = resource.getrusage(resource.RUSAGE_CHILDREN)
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as out:
        child = subprocess.Popen(
            [
                sys.executable,
                "-IB",
                "-m",
                "balatro_lab.scientist",
                str(job),
                spec.model_dump_json(),
            ],
            cwd=ROOT,
            start_new_session=True,
            stdout=out,
            stderr=out,
            env={
                **{
                    k: os.environ[k]
                    for k in (
                        "LAB_INFERENCE_SOCKET",
                        "LAB_READER_SOCKET",
                        "LAB_REVISION",
                    )
                    if k in os.environ
                },
                "PATH": "/usr/bin",
                "LANG": "C.UTF-8",
                "LAB_HOME": str(HOME),
                "OMP_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
            },
        )
        try:
            with db() as c:
                record(
                    c,
                    job,
                    "process",
                    {
                        "pid": child.pid,
                        "start": psutil.Process(child.pid).create_time(),
                    },
                )
            while child.poll() is None:
                if os.getpid() == 1:
                    for orphan in psutil.Process().children():
                        if orphan.pid != child.pid:
                            try:
                                os.waitpid(orphan.pid, os.WNOHANG)
                            except ChildProcessError:
                                pass
                if monitor:
                    monitor.update()
                    sample = getattr(monitor, "info", {})
                    gpu_peak = max(gpu_peak, sample.get("used") or 0)
                    if sample.get("gpu") is not None:
                        gpu_use.append(sample["gpu"])
                with db() as c:
                    c.execute("update control set heartbeat=?", (time.time(),))
                    if (
                        c.execute(
                            "select status from jobs where id=?", (job,)
                        ).fetchone()[0]
                        == "cancelled"
                    ):
                        cancelled = True
                        break
                    last = c.execute(
                        "select coalesce(max(id),0) from events where job=?", (job,)
                    ).fetchone()[0]
                    if last != last_event:
                        last_event = last
                        last_progress = time.monotonic()
                if time.monotonic() - last_progress > 900:
                    error = "No verified stage progress in 15 minutes"
                if psutil.disk_usage(HOME).free < 1024**3:
                    error = "Less than 1 GiB free disk"
                if not error and time.monotonic() - started > spec.timeout:
                    error = "Exceeded wall time"
                try:
                    p = psutil.Process(child.pid)
                    peak = max(
                        peak,
                        sum(
                            x.memory_info().rss
                            for x in [p, *p.children(recursive=True)]
                        ),
                    )
                    if peak > 16 * 1024**3:
                        error = "Exceeded 16 GiB RSS budget"
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
                if error:
                    break
                time.sleep(0.5)
        finally:
            try:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
                    try:
                        child.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        pass
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
    with db() as c:
        row = c.execute("select * from jobs where id=?", (job,)).fetchone()
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        record(
            c,
            job,
            "usage",
            {
                "seconds": time.monotonic() - started,
                "allocation": allocation(c, job, time.monotonic() - started),
                "peak_sampled_rss": peak or None,
                "peak_device_mib": gpu_peak or None,
                "device_utilization_pct": sum(gpu_use) / len(gpu_use)
                if gpu_use
                else None,
                "cpu_seconds": usage.ru_utime
                + usage.ru_stime
                - consumed.ru_utime
                - consumed.ru_stime,
                "attempt": row["attempt"],
                "cancelled": cancelled or row["status"] == "cancelled",
                "disk_growth": max(0, disk_start - psutil.disk_usage(HOME).free),
            },
        )
        if row["status"] != "running":
            return
        session = c.execute("select job,mode from research_session").fetchone()
        active = session["job"] == job and session["mode"] == "running"
        if child.returncode or error:
            with path.open("rb") as source:
                source.seek(max(0, path.stat().st_size - 3000))
                tail = source.read(3000).decode(errors="replace")
            if (
                error == "Exceeded wall time"
                and active
                and spec.universal
                and continue_stage(c, job)
            ):
                return
            fail(c, row, error or tail or f"Exit {child.returncode}")
        else:
            c.execute("update jobs set status='done' where id=?", (job,))
            incumbent.finish(c, job, spec)
            failed = incumbent.latest(c, job, "study_result").get("failed")
            if active:
                if failed:
                    autonomy.failure(c, "Prototype exhausted its repair budget")
                else:
                    c.execute(
                        "update research_session set failures=0,error=null,retry_at=0 where id=1"
                    )
            record(
                c,
                job,
                "done",
                {"seconds": time.monotonic() - started, "measured": not failed},
            )


def main(once=False, *, boundary=None):
    if not once:
        # PID 1 in a private PID namespace must explicitly handle termination.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    init()
    with (
        (HOME / "worker.lock").open("a") as lock,
        ThreadPoolExecutor(max_workers=1) as planner,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with db() as c:
            for row in c.execute("""select json_extract(payload,'$.pid'),json_extract(payload,'$.start')
            from events join jobs on jobs.id=events.job where kind='process' and jobs.status in ('running','cancelled')"""):
                try:
                    proc = psutil.Process(row[0])
                    if (
                        proc.create_time() == row[1]
                        and proc.uids().real == os.getuid()
                        and os.getpgid(proc.pid) == proc.pid
                        and "balatro_lab.scientist" in proc.cmdline()
                    ):
                        os.killpg(row[0], signal.SIGKILL)
                except (psutil.NoSuchProcess, psutil.AccessDenied, ProcessLookupError):
                    pass
        recover()
        next_notes = 0
        if not once:
            notebook.initialize()
        monitor = None if once else Monitor()
        while True:
            if boundary and boundary():
                return
            reap_sandboxes()
            if monitor:
                monitor.update()
            if time.monotonic() >= next_notes and not once:
                try:
                    notebook.maintain()
                    library.sync()
                except Exception:
                    logging.getLogger(__name__).exception(
                        "Notebook update failed. Research ledger remains separate."
                    )
                next_notes = time.monotonic() + 60
            with (HOME / "admission.lock").open("a") as permit:
                try:
                    fcntl.flock(permit, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    if once:
                        return
                    time.sleep(1)
                    continue
                refill()
                if not once:
                    future = planner.submit(autonomy.refill)
                    while not future.done():
                        with db() as c:
                            c.execute("update control set heartbeat=?", (time.time(),))
                        monitor.update()
                        time.sleep(0.5)
                    future.result()
                else:
                    autonomy.refill()
                task = claim()
                if task:
                    run_one(*task, monitor=monitor)
                    next_notes = 0
            if not task and not once:
                time.sleep(1)
            if once:
                return


if __name__ == "__main__":
    main("--once" in sys.argv)
