"""Only one local coordinator. A process group bounds and isolates each trial."""

import fcntl
import os
import signal
import subprocess
import sys
import time

import psutil

from .store import HOME, ROOT, Spec, claim, db, enqueue, fail, init, record, recover


def schedule(spec):
    with db() as c:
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
                enqueue(c, spec.model_copy(update={"delay": 0}))


def run_one(job, spec):
    path = HOME / f"worker-{job}.log"
    started = time.monotonic()
    error = None
    with path.open("a") as out:
        child = subprocess.Popen(
            [
                sys.executable,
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
                **os.environ,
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
                with db() as c:
                    c.execute("update control set heartbeat=?", (time.time(),))
                    if (
                        c.execute(
                            "select status from jobs where id=?", (job,)
                        ).fetchone()[0]
                        == "cancelled"
                    ):
                        return
                if time.monotonic() - started > spec.timeout:
                    error = "Exceeded wall time"
                try:
                    p = psutil.Process(child.pid)
                    if (
                        sum(
                            x.memory_info().rss
                            for x in [p, *p.children(recursive=True)]
                        )
                        > 16 * 1024**3
                    ):
                        error = "Exceeded 16 GiB RSS budget"
                except psutil.NoSuchProcess:
                    pass
                if error:
                    break
                time.sleep(0.5)
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
    with db() as c:
        row = c.execute("select * from jobs where id=?", (job,)).fetchone()
        if row["status"] != "running":
            return
        if child.returncode or error:
            fail(
                c, row, error or path.read_text()[-3000:] or f"Exit {child.returncode}"
            )
            if row["attempt"] > spec.retries and spec.kind == "cycle":
                c.execute("update control set schedule=null")
        else:
            c.execute("update jobs set status='done' where id=?", (job,))
            record(c, job, "done", {"seconds": time.monotonic() - started})


def main(once=False):
    init()
    with (HOME / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with db() as c:
            for row in c.execute("""select json_extract(payload,'$.pid'),json_extract(payload,'$.start')
            from events join jobs on jobs.id=events.job where kind='process' and jobs.status in ('running','cancelled')"""):
                try:
                    if psutil.Process(row[0]).create_time() == row[1]:
                        os.killpg(row[0], signal.SIGKILL)
                except (psutil.NoSuchProcess, ProcessLookupError):
                    pass
        recover()
        while True:
            refill()
            task = claim()
            if task:
                run_one(*task)
            elif not once:
                time.sleep(1)
            if once:
                return


if __name__ == "__main__":
    main("--once" in sys.argv)
