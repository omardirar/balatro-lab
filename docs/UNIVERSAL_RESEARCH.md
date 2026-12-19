# Universal research laboratory

Open the [local console](http://127.0.0.1:8765/lab/) and choose **START RESEARCH**. The existing Pangolin route serves the same dashboard. The session starts from the development ledger and notebook. Qwen chooses a question, configuration, objective, experiment type and sample size. The worker pins the incumbent and executes the validated request. **PAUSE RESEARCH** lets active work finish. **RESUME RESEARCH** picks up the session or a queued retry. **STOP RESEARCH** cancels the current autonomous experiment and preserves its recorded evidence.

## Milestones

| Milestone | Main files | Verification |
| --- | --- | --- |
| Audit | Existing ledger, notebooks, deployment units and simulator reports | Clean checkpoint `14f46a6`. The Rust engine is supplied by Jackdaw’s pinned wheel. Existing Python search, SQLite evidence, React, Ollama, replay and containment remain in place. |
| Context | `context.py`, `search.py`, `evaluate.py`, `train.py` | Tests exercise all 120 configurations at the search and feature boundaries. Replay preserves the context. Legacy 10-feature checkpoints remain loadable. |
| Training | `train.py`, `store.py` | 270 self-play games in the first live trial produced 3,231 tactical examples across 120 configurations. Each cell had two games and 30 cells received a third. The roster is written before simulation begins. |
| Scientist | `autonomy.py`, `scientist.py`, `worker.py`, `relay.py` | Real Qwen selected, trained, evaluated and reviewed an experiment. A restarted worker loaded that result and completed a second experiment. |
| Knowledge | `notebook.py`, `records.py`, `RESEARCH_CHARTER.md` | Tests cover restart, corrective annotations and qualification isolation. Prompts include development coverage, selected action tapes and scoped notebook evidence. |
| Dashboard | `apps/dashboard/`, `console.py`, `httpguard.py` | Chromium exercised all four lifecycle buttons, five views, the 120-cell matrix, the static service worker and 360 px layout. |
| Strategy | `search.py`, `incumbent.py` | Simulator trials compared rollout and shop modes with frozen programs. Both alternatives remain available for research. |
| Evaluation | `evaluate.py`, `tests/test_autonomy.py`, `scripts/matrix.py` | 120 unassisted configurations completed and replayed over 3,493 actions. Tests cover rejection on a negative transfer cell, restart reuse and final evidence exclusion. |
| Planning research | `planning.py`, `studies.py`, `prototypes.py`, `portfolio.py` | Public-view reconstruction, independent stochastic worlds, UCT/PUCT, sampled expectimax, budgeted beam search, leaf-value callbacks, equal root sampling, paired intervals, and family-wise alpha spending are covered by focused tests. No Balatro win-rate gain has been measured yet. |

## Measured development outcomes

| Study | Baseline | Candidate | Primary result |
| --- | --- | --- | --- |
| Qwen cycle 1, Red Deck, White Stake, 20 pairs | 0 wins, mean ante 3.85 | 0 wins, mean ante 3.45 | Inconclusive. Wilson win interval 0–16.1% for each policy. 19 action tapes changed. |
| Qwen cycle 2, same configuration, 50 pairs | 0 wins, mean ante 3.70 | 0 wins, mean ante 3.54 | Inconclusive. Wilson win interval 0–7.1% for each policy. 46 action tapes changed. |
| Deployed job 27, Blue Deck, Gold Stake, 32 pairs | 0 wins, mean ante 3.031 | 0 wins, mean ante 3.000 | Inconclusive. 24 action tapes changed. No promotion. |
| Survival rollout, one smoke seed per configuration | 0/120 wins, mean ante 3.225 | 0/120 wins, mean ante 3.058 | No demonstrated improvement. 118 action tapes changed. |
| Shared vs deck-adapter reranker, matched teacher and one smoke seed per configuration | 0/120 wins, mean ante 2.542 | 0/120 wins, mean ante 2.508 | No demonstrated gain. The adapter changed 59 action tapes. |
| Build-aware shops, four smoke seeds per configuration | 1/480 wins, mean ante 2.125 | 0/480 wins, mean ante 2.150 | Inconclusive on wins. 220 action tapes changed. |

The isolated Qwen runs used overlapping development seeds. A third cycle used the second experiment as a source after validation rejected a mislabeled replication. It compared 20 pairs with 0 wins per arm and a mean ante of 3.85 for the baseline and 3.55 for the candidate. An audit replay of one archived loss found a highest immediate preview of 425 chips against a requirement of 3,931. The selected hand matched that preview, so the terminal action alone could not explain the loss.

Deployed job 27 was selected after the dashboard’s Start endpoint was activated. CUDA training used 2,955 decisions from 270 self-play games. The trial ran for 68 seconds after the worker claimed it. The verification session was stopped after the result was recorded. A separate fixture replicated a frozen pair on eight fresh development seeds and measured 0 wins in both arms.

The first deployed run exposed an unsupported division expression. The interpreter now accepts division by a bounded positive literal and rejects variables and zero in the denominator. The second deployed run completed. The direction prompt now labels coverage fields to reduce confusion between job identifiers and counts. Qwen’s reasoning remains an interpretation.

The dedicated replication operation repeats a frozen development pair with a fresh host-derived seed set. Technical studies rerun the exact measured prototype, planner budget, and frozen training model where applicable, and record the implementation hash and seed domain. Replications cannot be retained or request integration review. Model selection uses the primary objective. A local winner must complete a four-pair-per-cell transfer screen across all 120 configurations with zero observed negative cells before promotion. That screen detects some regressions at low cost. It leaves substantial uncertainty about smaller effects. The local operator can withdraw a screened version with `.venv/bin/python -m balatro_lab.incumbent JOB_ID`. Final qualification remains a separate operator action.

The first development evidence supports continued investigation. Independent Gold Stake strength, sustained multi-day operation, evidence in favour of adapters, learned state-value training, search-generated replay, and physical iOS installation remain open. Tactical inference uses the shared deck and stake embeddings with structured live mechanics. The current scoring core is Jackdaw. Training primarily learns from a heuristic teacher and remains sparse in wins. The new planning callbacks can evaluate public search leaves but do not train a learned value model.
