# Project status · 18 December 2026

The local research platform and bounded LAN dashboard are running on the Omarchy workstation. The current player is far from competitive; no cross-deck held-out claim has been attempted.

* `balatro-lab-worker`, `balatro-lab-serve` and `balatro-lab-lan` are active user services. The local console is at [127.0.0.1:8765](http://127.0.0.1:8765/lab/); the LAN gateway binds `192.168.1.214:8765` on `wlp7s0`. The LAN API and overview returned HTTP 200 locally. The installed dashboard was built and checked at a 390 px browser viewport.
* The persisted schedule requests Red Deck Gold Stake cycles with 32 paired development games, three workers and a 3,600 second idle interval. Qwen runs on demand and unloads after inference. Check `/api/monitor` locally or `/api/lab/overview` through the restricted console.
* The research ledger and notebook both pass SQLite integrity checks. The notebook mirrors eligible development cycles into append-only notes and memory; the model context excludes held-out and qualification data. Existing benchmarks and game limitations are summarized in `VERIFICATION_REPORT.md` and `KNOWN_ISSUES.md`.
* Pangolin resource creation, external DNS/TLS, Newt routing, authentication and iPhone access remain unverified; the operator will create the resource. The public hostname is not pinned yet. The previous UFW audit found default-deny input with no rule for port 8765. Adding a narrowly scoped firewall rule requires administrator authentication, which was unavailable during this deployment.
* The local Lua referee passed five runs. Graphical Steam lockstep is outstanding. The simulation uses the pinned Jackdaw wheel with all content unlocked. Training requires a matching local qualification report.
* Runtime databases and model artifacts remain under `data/`, outside Git. See the README for service and network instructions.
