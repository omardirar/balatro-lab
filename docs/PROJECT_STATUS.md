# Project status · 18 December 2026

## Autonomous research branch · 23 December 2026

The [new controller](AUTONOMY.md) supports automatic promotion and rollback of sandboxed players. The hardware results below describe prior deployments. The release candidate still needs the native isolation checks, live model and CUDA runs and a multi-day trial on the workstation.

## Prior deployment

The local research platform and bounded LAN dashboard are running on the Omarchy workstation. The current player is far from competitive; no cross-deck held-out claim has been attempted.

* `balatro-lab-worker`, `balatro-lab-serve` and `balatro-lab-lan` are active user services. The local console is at [127.0.0.1:8765](http://127.0.0.1:8765/lab/); the LAN gateway binds `192.168.1.214:8765` on `wlp7s0`. The LAN API and overview returned HTTP 200 locally. The installed dashboard was built and checked at a 390 px browser viewport.
* The persisted schedule requests Red Deck Gold Stake cycles with 32 paired development games, three workers and a 3,600 second idle interval. Qwen runs on demand and unloads after inference. Check `/api/monitor` locally or `/api/lab/overview` through the restricted console.
* The research ledger and notebook both pass SQLite integrity checks. The notebook mirrors eligible development cycles into append-only notes and memory; the model context excludes held-out and qualification data. Existing benchmarks and game limitations are summarized in `VERIFICATION_REPORT.md` and `KNOWN_ISSUES.md`.
* The operator confirms the Pangolin resource at `https://balatro-lab.dirar.xyz` works. An unauthenticated public request returned HTTP 401 over TLS accepted by the system trust store, consistent with the protected resource. The LAN gateway pins that exact Host name and its user service is active; local `/api/lab/health` returns HTTP 200. The readable UFW rules contain an inbound TCP 8765 allow on `wlp7s0` from Newt at `192.168.1.131` to `192.168.1.214`. Runtime UFW status still requires administrator authentication. Authenticated mobile access has not been independently checked here; the current firewall rule admits Newt only, so other home LAN devices do not have a corresponding allow rule.
* The local Lua referee passed five runs. Graphical Steam lockstep is outstanding. The simulation uses the pinned Jackdaw wheel with all content unlocked. Training requires a matching local qualification report.
* Runtime databases and model artifacts remain under `data/`, outside Git. See the README for service and network instructions.

## Advanced research engine update · 19 December 2026

The current branch adds a public-observation-only planning adapter and host-owned UCT, PUCT, sampled expectimax, and beam search to technical studies. Prototypes provide a rollout policy and optional bounded value callback inside the existing sandbox. The Qwen planner now records complete staged proposals and receives adaptive, development-only research-family allocations. Paired confidence intervals, within-family alpha spending, search costs, and proposal history are visible in the programme dashboard.

The implementation has been covered by focused local tests, including public-state reconstruction, stochastic sampling, action legality, sandbox import isolation, budget fairness, portfolio isolation, and complete prompt delivery. This update does not record a live Qwen study, a controlled search win-rate gain, or a 95% Gold Stake result. Direct learned value/policy training, search-generated data, multi-day soak, and independent qualification remain open.
