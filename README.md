# Balatro Lab

A local experimental research system for Balatro 1.0.1o. Open [the console](http://127.0.0.1:8765/lab/) on the host. The dashboard is responsive for mobile browsers and exposes only a bounded operator API. The player is still weak. See [verification](docs/VERIFICATION_REPORT.md) before interpreting results.

## Run from this checkout

On the configured machine, run `scripts/start.sh` to start any missing user services. Open the console and click **START RESEARCH**. Local Qwen reviews the development ledger, chooses the objective and experiment, and continues after the measured results are recorded. **PAUSE RESEARCH** lets active work finish before taking another decision. **RESUME RESEARCH** continues from the saved state. **STOP RESEARCH** cancels the active autonomous experiment and retains recorded evidence. The Scientist and Memory views show the reasoning and its supporting measurements.

The universal training mode uses a minimum of two self-play games for each of the 120 deck and stake combinations, with extra games for weak or uncertain cells. A local winner must pass a separate 120-cell development transfer screen before it becomes the shared incumbent. An operator can withdraw a screened version with `.venv/bin/python -m balatro_lab.incumbent JOB_ID`. Qualification remains an explicit local operation. See [the research charter](docs/RESEARCH_CHARTER.md) and [verification](docs/UNIVERSAL_RESEARCH.md).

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

## Home LAN and Pangolin access

The loopback service does not listen on a public interface. To enable the separate, restricted Wi-Fi gateway, run:

```bash
.venv/bin/python scripts/services.py install --component lan
```

This enrolls the active NetworkManager profile for `wlp7s0`, follows its assigned IPv4 address, and enables a user service bound to `192.168.1.0/24` on port `8765`. Keep a DHCP reservation for the workstation or configure a stable local DNS target on the Newt host. The gateway stops serving if the configured interface or subnet changes.

Create the Pangolin resource yourself through the existing Newt connector on `cherry` (`192.168.1.131`), targeting the workstation's LAN address on TCP port `8765`. Preserve the resource's public Host header. Do not forward a router port or expose the workstation's WAN/IPv6 address. After you know the public hostname, set `public_host` in `~/.config/balatro-lab/lan.toml` to that exact DNS name and rerun the install command to pin Host validation.

Pangolin supplies remote authentication. Direct home LAN access bypasses Pangolin and permits every client in the configured subnet to inspect the dashboard and use its controls. The final LAN hop is HTTP. The prior firewall audit found UFW enabled with a default-deny input policy and no dashboard rule. If that is still current, allow only this route:

```bash
sudo ufw allow in on wlp7s0 from 192.168.1.0/24 to 192.168.1.214 port 8765 proto tcp
```

See [deployment design](docs/DEPLOYMENT_DESIGN.md) and [security audit](docs/SECURITY_AUDIT.md) for trust boundaries and remaining checks.

## Handover

Read [project status](docs/PROJECT_STATUS.md), [architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md), [known issues](docs/KNOWN_ISSUES.md), [next steps](docs/NEXT_STEPS.md), [roadmap](docs/ROADMAP.md) and [changes](docs/CHANGELOG.md). The old drafts and superseded router sources in docs/archive are historical only. Do not execute their reset instructions.
