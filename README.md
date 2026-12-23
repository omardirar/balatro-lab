# Balatro Lab

A local experimental research system for Balatro 1.0.1o. Open [the console](http://127.0.0.1:8765/lab/) on the host. The dashboard is responsive for mobile browsers and exposes only a bounded operator API. The player is still weak. See [verification](docs/VERIFICATION_REPORT.md) before interpreting results.

## Run from this checkout

On the configured workstation, use the managed worker and local service installed below. See [autonomous operation](docs/AUTONOMY.md) for the selection rules, observation mode, backups, model settings and release checks. Open the console and click **START RESEARCH**. Local Qwen reviews the development ledger, chooses the objective and experiment, and continues after the measured results are recorded. **PAUSE RESEARCH** lets active work finish before taking another decision. **RESUME RESEARCH** continues from the saved state. **STOP RESEARCH** cancels the active autonomous experiment and retains recorded evidence. The Scientist and Memory views show the reasoning and its supporting measurements.

The host can automatically promote built-in programs and isolated Python, Lua and planning agents. Every playable challenger must clear replay, comparison, independent confirmation, transfer and activation checks. A promoted sandbox agent stays sandboxed. The next research task checks for regression and can roll back automatically. Operator withdrawal is available with `.venv/bin/python -m balatro_lab.incumbent JOB_ID`. Final qualification stays separate.

For a new installation on Arch Linux x86-64 with Node/npm, uv, Git, GNU make, GCC, an NVIDIA driver, local Ollama and your Steam copy installed, run from the project root.

```bash
uv sync --locked --python 3.12
npm --prefix apps/dashboard ci
npm --prefix apps/dashboard run build
ollama list  # qwen3.5:9b must be local on 127.0.0.1:11434
scripts/reference.sh
.venv/bin/python scripts/qualify.py
.venv/bin/python scripts/services.py verify
.venv/bin/python scripts/services.py install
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

Each submit command prints a job ID. Keep one worker. Reserve `scripts/start.sh` for transient local testing. Install the managed worker and loopback service before enabling the optional LAN gateway. Before updates, drain the queue and use the [snapshot and verification procedure](docs/AUTONOMY.md).

## Home LAN and Pangolin access

The loopback service does not listen on a public interface. To enable the separate, restricted Wi-Fi gateway, run:

```bash
.venv/bin/python scripts/services.py install --component lan
```

This enrolls the active NetworkManager profile for `wlp7s0`, follows its assigned IPv4 address, and enables a user service bound to `192.168.1.0/24` on port `8765`. Keep a DHCP reservation for the workstation or configure a stable local DNS target on the Newt host. The gateway stops serving if the configured interface or subnet changes.

The [workstation handover](docs/NEXT_STEPS.md) records a working Pangolin route through Newt on cherry and a pinned public hostname. Verify the live configuration before making network changes. Keep the full local API and inference service private.

Pangolin supplies remote authentication. Direct LAN users who can reach the gateway can operate its controls. Keep the existing narrow firewall scope. The following example is only for an intentional expansion to the entire trusted home subnet.

```bash
sudo ufw allow in on wlp7s0 from 192.168.1.0/24 to 192.168.1.214 port 8765 proto tcp
```

See [deployment design](docs/DEPLOYMENT_DESIGN.md) and [security audit](docs/SECURITY_AUDIT.md) for trust boundaries and remaining checks.

## Handover

Read [project status](docs/PROJECT_STATUS.md), [architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md), [known issues](docs/KNOWN_ISSUES.md), [next steps](docs/NEXT_STEPS.md), [roadmap](docs/ROADMAP.md) and [changes](docs/CHANGELOG.md). The old drafts and superseded router sources in docs/archive are historical only. Do not execute their reset instructions.
