# Balatro Lab

A local experimental research system for Balatro 1.0.1o. Open [the console](http://127.0.0.1:8765/lab/) on the host. The player is still weak. See [verification](docs/VERIFICATION_REPORT.md) before interpreting results.

## Run from this checkout

On the configured machine, run `scripts/start.sh` to start any missing user services. The launcher is idempotent. The worker picks up queued jobs and the persisted schedule. **Pause cycles** prevents another automatic submission. **Stop job** cancels a specific queued or running job. Pause first when stopping a continuous campaign. The interval shown is the minimum idle time between cycles. The dashboard's Start cycles button uses 60 seconds.

For a new installation on Arch Linux x86-64 with Node/npm, uv, Git, GNU make, GCC, an NVIDIA driver, local Ollama and your Steam copy installed, run from the project root.

```bash
uv sync --locked --python 3.12
npm --prefix apps/dashboard ci
npm --prefix apps/dashboard run build
ollama list  # qwen3.5:9b must be local on 127.0.0.1:11434
scripts/reference.sh
.venv/bin/python scripts/qualify.py
scripts/start.sh
```

The reference uses an independent Python 3.13 environment for upstream tests. The main project runs on 3.12 and uses Jackdaw's official Linux wheel. The reference reads game files locally. Keep data private. If your Steam library is elsewhere, set BALATRO_GAME_DIR for reference setup. No game installation or profile writes are necessary.

```bash
.venv/bin/balatro-lab cycle --config '{"games":16,"workers":3}'
.venv/bin/balatro-lab train --config '{"device":"cuda","epochs":10,"lr":0.002}'
.venv/bin/balatro-lab benchmark --config '{"objective":"endless","deck":"plasma","stake":1}'
curl -fsSL http://127.0.0.1:8765/api/monitor
journalctl --user -u balatro-lab-worker -u balatro-lab-serve -n 30
systemctl --user stop balatro-lab-worker balatro-lab-serve
```

Each submit command prints a job ID. Without systemd, run `.venv/bin/balatro-lab worker` and `.venv/bin/balatro-lab serve` in separate terminals. Run one worker only. After source changes, stop services when idle, rebuild the UI if needed, requalify engine changes and restart. The transient units expire when the user manager exits. They do not install boot services.

## Handover

Read [project status](docs/PROJECT_STATUS.md), [architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md), [known issues](docs/KNOWN_ISSUES.md), [next steps](docs/NEXT_STEPS.md), [roadmap](docs/ROADMAP.md) and [changes](docs/CHANGELOG.md). The old drafts and superseded router sources in docs/archive are historical only. Do not execute their reset instructions.
