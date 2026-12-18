"""Immutable artifact publication and bounded, verified reads by the host."""

import hashlib
import os
import re
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

MODEL = re.compile(r"model-([1-9][0-9]*)-([1-9][0-9]*)-([0-9]+)\.pt")
DATASET = re.compile(r"train-([1-9][0-9]*)\.json")
MAX_MODEL = 2 << 20
MAX_DATA = 56 << 20


def sha(body):
    return hashlib.sha256(body).hexdigest()


def read_verified(root, job, row, *, model=True):
    pattern = MODEL if model else DATASET
    match = pattern.fullmatch(row["name"])
    if not match or int(match[1]) != job or (model and int(match[2]) != row["epoch"]):
        raise ValueError("Artifact name does not belong to this job")
    budget = MAX_MODEL if model else MAX_DATA
    fd = os.open(Path(root) / row["name"], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > budget:
            raise ValueError("Invalid artifact type or size")
        body = source.read(budget + 1)
    if not body or len(body) > budget or sha(body) != row["sha256"]:
        raise ValueError("Artifact digest mismatch")
    return body


def publish(path, body):
    """Publish a complete new inode without ever replacing an existing name."""
    if not (MODEL.fullmatch(path.name) or DATASET.fullmatch(path.name)):
        raise ValueError("Invalid artifact name")
    with NamedTemporaryFile(dir=path.parent, prefix=".publishing-", delete=True) as tmp:
        tmp.write(body)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path, follow_symlinks=False)
        dfd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
