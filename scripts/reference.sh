#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
ref=data/reference
pin=98ade1a1ceb92934cea5b9c8e7de6df0ed885e0c
if [[ ! -d $ref ]]; then
  git clone https://github.com/RealMyth21/balatro-bot "$ref"
  git -C "$ref" checkout --detach "$pin"
fi
test "$(git -C "$ref" rev-parse HEAD)" = "$pin"
cd "$ref"
uv sync --frozen --python 3.13 --extra sim
.venv/bin/python scripts/setup.py all
# Upstream Linux extraction misses the font presence checks during UI boot.
.venv/bin/python - <<'PY'
from balatro_bot.paths import game_dir,game_src
import zipfile
with zipfile.ZipFile(game_dir()/'Balatro.exe') as z:
    z.extractall(game_src(),[n for n in z.namelist() if n.startswith('resources/fonts/')])
PY
.venv/bin/python -m pytest tests/test_engine_smoke.py -q
