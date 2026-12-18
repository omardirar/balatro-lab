# Project status · 18 December 2026

Operational experimental platform on this host. The CPU simulator, player-view search, local CUDA training, SQLite ledger, Qwen, API and React controls have run together. The current player is far from competitive. No held-out claim has been attempted.

* The active user-session units are balatro-lab-serve and balatro-lab-worker. Visit [the dashboard](http://127.0.0.1:8765/lab/). Port 8000 belongs to the older server and was left alone.
* At handover the persisted schedule requests a Red Deck Gold Stake cycle with 32 paired development games, three workers and a 3,600 second idle interval. Qwen runs on demand and unloads after each inference. Check the live schedule and heartbeat via /api/monitor. Start missing transient units with scripts/start.sh after login.
* The first seven jobs include four completed Qwen cycles, a standalone training job, an Endless benchmark and a failed proposal. Five model versions and 24 training checkpoints exist. None was promoted. The latest 16-seed cycle recorded zero wins for both agents. The held-out set remains unused.
* The local Lua referee passed five runs. Graphical Steam lockstep is outstanding. The current default simulation uses the pinned Jackdaw wheel with all content unlocked. Training requires a matching local qualification report.
* Active state lives under data, outside Git. The software is checkpointed in Git. Use the README for commands and the verification report for measured results.
