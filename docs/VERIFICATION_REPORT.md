# Verification report · 19 December 2026

## Environment and external checks

The host exposed an RTX 4080 with 15.99 GiB usable VRAM, PyTorch 2.14.1+cu130 and local Ollama qwen3.5:9b. The main uv environment runs CPython 3.12.14. Source and runtime decisions are in DECISIONS.md.

| Check | Local result |
| --- | --- |
| Jackdaw 1.3.0 source build and default Python tests | 2,494 passed, 15 deselected |
| Rust release workspace excluding jackdaw-py | 183 passed with release fixtures |
| Jackdaw benchmarks | 9 passed. Native single environment 123,487 steps/s, vector 1,793,594 steps/s with 8 threads and 256 environments. Python BalatroEnvironment loop 6,830 steps/s. These are upstream benchmark workloads |
| cargo xtask verify-source | All 9 game data files matched Steam 1.0.1o-FULL |
| BalatroBot configuration, manager and platform tests | 44 passed, 8 skipped with automatic game startup disabled. CLI live setup did not find the expected injector |
| RealMyth21 reference | 60 passed, 3 skipped with its own pinned dependencies. All 6 engine smoke tests passed after addressing Linux font extraction |
| BalatroNET | Upstream tests.py completed on CPU in 8.5 minutes |
| Independent differential | Steam Lua via RealMyth21 and BalatroBot endpoints versus Jackdaw 1.3.0. Five terminal games, 224 actions, 229 RNG checks including resets, absolute tolerance 1e-13, 6 S11 pack variant observations, no reconciliations or unexplained differences |
| Full smoke matrix | All 15 decks × 8 stakes terminated over 3,508 actions with the greedy baseline, one smoke seed per stratum |
| Project verification | 16 pytest tests passed, Ruff clean, React production build and Chromium control test passed |
| Recovery | A dedicated CPU trainer was killed after epoch 4. A fresh worker restored the optimizer and completed 80 epochs in two attempts. Retained under data/drill-1797627529792434186 |

The reference qualification report is data/qualified-1797627286582875645.json. It used Black/Gold TESTSEED, Red/White ORACLE1, Plasma/Gold ORACLE2, Erratic/Blue ORACLE3 and Yellow/White ORACLE4. These seeds are outside the research splits. The matrix and an assisted ante-9 transition test verify execution only. No assisted game contributed to benchmark results.

## Recorded trials

| Job | Task | Paired development seeds | Baseline / candidate mean ante | Result |
| --- | --- | ---: | --- | --- |
| 1 | Standalone CUDA training, four epochs | 4 | 3.25 / 3.25 | No wins |
| 2 | First Qwen experiment, discard utilities and reranker | 8 | 1.375 / 2.75 | No wins, no promotion |
| 3 | Plasma White Stake, Endless objective | 4 | 3.75 / 3.00 | No organic win, paired sign p = .625 |
| 4 | Invalid proposal | 0 | — | Rejected after retries. Preserved error led to feedback and bounded min/max |
| 5 | Expanded rule language | 12 | 1.50 / 2.667 | No wins |
| 6 | Search incumbent, conditional discard and network | 16 | 2.75 / 2.75 | No wins |
| 7 | Qwen proposal corrected after validation, one sampled world versus two, rule changes and CUDA reranking | 16 | 2.75 / 2.6875 | 16 changed action traces. No wins |

Job 7 ran from revision 951ff05. Qwen proposed conditional discard utilities, requested train_and_compare, generated 16 training trajectories and trained for five CUDA epochs. The host ran regression tests and evaluated the candidate against the search incumbent. Both agents won 0/16 on Red Deck Gold Stake. Each Wilson 95% interval spans 0–19.36%. There were no discordant wins and the paired sign p-value was 1. The candidate remained inactive. Qwen recorded a follow-up hypothesis about retaining valuable cards. This is a proposed experiment. Neither causation nor superiority follows from these samples. The older trials have overlapping development seeds and different baselines. Do not pool them.

At handover the ledger contained 120 evaluation game records, 56 self-play records, 24 epoch checkpoints, five models, four findings and six paired results. The final set was never run. Prompt and model digests, action tapes, source hashes and regression records are available via /api/events. The original databases were excluded from all tests.

## Reproduction

Run from the checkout with the environment described in README.md. The final two commands create new private records. The drill only stops the subprocess it started in a dedicated directory.

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check src backend tests scripts
npm --prefix apps/dashboard run build
npm --prefix apps/dashboard test
.venv/bin/python scripts/matrix.py
.venv/bin/python scripts/qualify.py
.venv/bin/python scripts/verify_recovery.py
```

The browser test uses Chromium and a temporary database on 127.0.0.1:18765. A separate check opened the deployed UI at 127.0.0.1:8765, observed its worker, GPU and historical job results and submitted job 7 through the API. Host socket and GPU access are necessary for integrated verification.

## Restricted dashboard and notebook follow-up

The LAN-facing API now serves only explicit experiment, health, matrix, notebook, digest and conversation routes plus validated job controls. The gateway uses the private Unix socket and rejects legacy API paths, cross-origin writes and caller-selected upstreams. The notebook is stored separately from the append-only research ledger. Its summaries and the Qwen conversation context exclude held-out and qualification inputs; qualification results appear only in the dedicated detail and aggregate matrix.

After implementation, `.venv/bin/python -m pytest -q` passed 42 tests, Ruff passed, `scripts/services.py verify` passed, the dashboard production build succeeded, and the Chromium mobile viewport test passed at 390 px. The installed local and LAN listeners returned HTTP 200 for health and overview; `ss` showed only `127.0.0.1:8765` and `192.168.1.214%wlp7s0:8765`. Research and notebook SQLite integrity checks both returned `ok`.

The LAN test was made from the workstation itself. Pangolin resource creation, Newt-to-workstation reachability, external DNS, TLS, authentication enforcement and iPhone behavior remain unverified. `sudo -n ufw status` could not run because the workstation requires an administrator password; the earlier audit recorded default-deny input and no dashboard allow rule. Use only the narrowly scoped rule in README if that remains current.

## Advanced research engine verification · 19 December 2026

After the planning, portfolio, technical replication, and deployment changes, the complete project suite passed: 88 pytest tests, Ruff across `src backend tests scripts`, the dashboard production build, and the Chromium dashboard test at 360 and 390 px. The dashboard test exercised the new adaptive allocation view. The suite includes direct-versus-`SimBackend` action/score agreement, detached planning reconstruction, independent sampled future draws, adversarial RNG/seed/order field rejection, legal action application, UCT/PUCT public-state tree reuse, equal-budget expectimax/beam root coverage, sandbox import isolation, host replay, technical replication with a frozen source hash and fresh seed domain, relay schema acceptance, worker read-only mounts, deployment restart safeguards, and portfolio exclusion of held-out and qualification results. One existing Starlette/HTTPX deprecation warning remains.

The five-game Lua/Rust reference differential and the 120-configuration smoke matrix documented above predate this implementation and were not rerun: this change does not modify Jackdaw or the simulator bridge. The in-suite direct/bridge differential check was rerun as part of the full suite. Paired difference intervals use a t approximation and are marked unavailable when observed paired variance is zero; per-arm win rates retain Wilson intervals. No live Qwen study, planning win-rate comparison, full new smoke matrix, or final qualification was run. The added algorithms are correctness- and budget-tested feasibility implementations; their Balatro strength is unknown. The 95% Gold Stake target remains unverified.

The managed worker, loopback API/dashboard, inference relay, source reader, and LAN gateway were installed from the final source and are active. `/api/lab/health` returned a fresh healthy response on loopback and the LAN address. The programme API returned the adaptive portfolio fields. The worker's unit reports the deployed Git revision and mounts the research portfolio document read-only.
