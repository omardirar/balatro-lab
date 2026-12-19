"""Run with .venv/bin/python scripts/demo_research.py on a qualified lab."""

import os
import shutil
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
home = Path(tempfile.mkdtemp(prefix="demo-", dir=root / "data"))
os.environ["LAB_HOME"] = str(home)
from balatro_lab.demo import demonstrate

for report in (root / "data").glob("qualified-*.json"):
    shutil.copy(report, home)
demonstrate()
