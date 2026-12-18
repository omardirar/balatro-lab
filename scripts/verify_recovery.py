"""Terminate a dedicated local training process between epochs and verify recovery."""

import os
import shutil
import subprocess
import sys
import time

from balatro_lab.evaluate import qualification
from balatro_lab.store import HOME, ROOT


def verify():
    folder = HOME / f"drill-{time.time_ns()}"
    folder.mkdir()
    report = qualification()
    shutil.copyfile(HOME / report, folder / report)
    env = {**os.environ, "LAB_HOME": str(folder), "OMP_NUM_THREADS": "1"}
    print(folder, flush=True)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from balatro_lab.store import Spec,init,submit;init();submit(Spec(kind='train',games=2,workers=1,epochs=80,device='cpu'))",
        ],
        env=env,
        cwd=ROOT,
        check=True,
    )
    import sqlite3

    with sqlite3.connect(folder / "research.db") as db:

        def epochs():
            return db.execute(
                "select count(*) from events where kind='checkpoint'"
            ).fetchone()[0]

        cmd = [sys.executable, "-m", "balatro_lab.worker", "--once"]
        with subprocess.Popen(cmd, env=env, cwd=ROOT) as worker:
            deadline = time.monotonic() + 60
            while not epochs():
                if time.monotonic() > deadline or worker.poll() is not None:
                    raise RuntimeError("No first epoch")
                time.sleep(0.003)
            pid = db.execute(
                "select json_extract(payload,'$.pid') from events where kind='process'"
            ).fetchone()[0]
            import psutil

            proc = psutil.Process(pid)
            if proc.ppid() != worker.pid:
                raise RuntimeError("Unexpected training process")
            proc.kill()
        interrupted = epochs()
        assert 0 < interrupted < 80
        time.sleep(2.1)
        subprocess.run(cmd, env=env, cwd=ROOT, timeout=90, check=True)
        resumed = db.execute(
            "select json_extract(payload,'$.epoch') from events where kind='resumed'"
        ).fetchone()[0]
        assert interrupted == resumed and epochs() == 80
        assert db.execute("select status,attempt from jobs").fetchone() == ("done", 2)
        print(
            f"Recovered after epoch {resumed}. All 80 epochs recorded across two attempts."
        )


if __name__ == "__main__":
    verify()
