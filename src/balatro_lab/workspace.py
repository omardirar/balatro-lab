"""Host-owned experimental branches. Never check out a remote tree or run hooks."""

import os
import subprocess
import tempfile
from pathlib import Path

from . import store


def snapshot(job, folder, attempt):
    """Publish a separate local Git project per revision. Files are fixed by the host."""
    branch = f"study-{job}-r{attempt}"
    target = folder / branch
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            root = Path(temp) / "project"
            root.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", *args],
                    cwd=root,
                    env={
                        "PATH": "/usr/bin",
                        "HOME": temp,
                        "GIT_CONFIG_NOSYSTEM": "1",
                        "GIT_CONFIG_GLOBAL": "/dev/null",
                        "GIT_TERMINAL_PROMPT": "0",
                        "GIT_ALLOW_PROTOCOL": "",
                        "GIT_AUTHOR_NAME": "Lab",
                        "GIT_AUTHOR_EMAIL": "study@localhost",
                        "GIT_COMMITTER_NAME": "Lab",
                        "GIT_COMMITTER_EMAIL": "study@localhost",
                    },
                    timeout=10,
                    text=True,
                ).strip()

            git("init", "--quiet", "--template=", "--initial-branch", branch)
            for name in (
                "plan.json",
                "lock.json",
                "sources.json",
                f"candidate-{attempt}.py",
                f"candidate-{attempt}.lua",
            ):
                if (folder / name).is_file():
                    (root / name).write_bytes((folder / name).read_bytes())
                    git("add", "--", name)
            git("commit", "--quiet", "--no-gpg-sign", "-m", branch)
            os.rename(root, target)
    commit = (target / ".git" / "refs" / "heads" / branch).read_text().strip()
    store.record_once(job, f"branch_{attempt}", name=branch, commit=commit)
