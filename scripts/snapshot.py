"""Create or restore a verified private snapshot, always into a fresh directory."""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import stat
from pathlib import Path

from balatro_lab import store


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def files(root):
    for directory, dirs, names in os.walk(root):
        here = Path(directory)
        if here == root:
            dirs[:] = [
                d for d in dirs if not d.startswith(("probe-", "demo-", "drill-"))
            ]
        if any((here / d).is_symlink() for d in dirs):
            raise ValueError("Cannot archive linked directories")
        for name in names:
            p = here / name
            if here == root and name.endswith(
                (".db-wal", ".db-shm", ".db-journal", ".lock", ".sock")
            ):
                continue
            if not stat.S_ISREG(p.lstat().st_mode):
                raise ValueError("Expected a regular artifact")
            yield p.relative_to(root)


def verify(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    root = folder / "data"
    paths = list(files(root))
    if not paths or set(map(str, paths)) != set(manifest["files"]):
        raise ValueError("Snapshot inventory mismatch")
    for key in paths:
        p = root / key
        if checksum(p) != manifest["files"][str(key)]:
            raise ValueError("Snapshot digest mismatch")
        if p.suffix == ".db" and p.parent == root:
            with sqlite3.connect(p.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
                if (
                    db.execute("pragma integrity_check").fetchone()[0] != "ok"
                    or db.execute("pragma foreign_key_check").fetchone()
                ):
                    raise ValueError("Invalid database snapshot")
    return paths


def snapshot(home, folder):
    home = home.resolve()
    folder = folder.resolve()
    if folder.is_relative_to(home) or not (home / "research.db").is_file():
        raise ValueError("Choose an existing lab and a separate archive path")
    with (home / "admission.lock").open("a") as permit:
        fcntl.flock(permit, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with sqlite3.connect(
            (home / "research.db").as_uri() + "?mode=ro", uri=True
        ) as src:
            if src.execute("select 1 from jobs where status='running'").fetchone():
                raise RuntimeError("Pause and drain active work first")
        keys = list(files(home))
        if shutil.disk_usage(folder.parent).free < sum(
            (home / k).stat().st_size for k in keys
        ) + (2 << 30):
            raise ValueError("Insufficient free disk for verified snapshot")
        folder.mkdir(mode=0o700)
        out = folder / "data"
        hashes = {}
        for key in keys:
            path = home / key
            target = out / key
            target.parent.mkdir(parents=True, exist_ok=True)
            if path.parent == home and path.suffix == ".db":
                with (
                    sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as src,
                    sqlite3.connect(target) as dest,
                ):
                    src.backup(dest)
            else:
                shutil.copy2(path, target)
            hashes[str(key)] = checksum(target)
        (folder / "manifest.json").write_text(
            json.dumps({"files": hashes}, sort_keys=True, indent=2)
        )
        verify(folder)


def restore(folder, target):
    folder = folder.resolve()
    target = target.resolve()
    if target.is_relative_to(folder):
        raise ValueError("Choose a fresh destination outside the archive")
    paths = verify(folder)
    target.mkdir(mode=0o700)
    for key in paths:
        p = target / key
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(folder / "data" / key, p)
        if checksum(p) != checksum(folder / "data" / key):
            raise ValueError("Restored file differs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", action="store_true")
    group.add_argument("--restore", type=Path)
    args = parser.parse_args()
    if args.restore:
        restore(args.folder, args.restore)
    elif args.verify:
        verify(args.folder.resolve())
    else:
        snapshot(store.HOME, args.folder)
    print("Verified", args.folder)
