# Advanced research engine audit

Audit performed on 19 December 2026 at `967475d` (`main`). The checkout was clean and matched `origin/main`. Recent commits add isolated technical studies, durable implementation attempts, source evidence, and a portfolio view; no local changes predated this work.

## Baseline checks

| Check | Result before changes |
|---|---|
| Python suite | 62 passed in 15.19 s; one Starlette/HTTPX deprecation warning |
| Ruff | Passed |
| Existing simulator | Jackdaw 1.3.0 pinned wheel, Rust extension outside this repository |
| User research databases | Existing production data stays under `data/`; tests use temporary ledgers |

The reports in `PROJECT_STATUS.md`, `KNOWN_ISSUES.md`, `VERIFICATION_REPORT.md`, `RESEARCH_CHARTER.md`, `RESEARCH_PLATFORM.md`, `UNIVERSAL_RESEARCH.md`, `SECURITY_AUDIT.md`, and `DECISIONS.md` were reviewed. They correctly state that the 95% Gold Stake objective has not been demonstrated, the final set has not been run, and the live Steam control path remains unverified.

## What works today

* `autonomy.py` selects one typed development job, pulls coverage and selected notebook findings, and can compare, train, replicate, or launch a technical prototype. It uses local Qwen through a structured response schema and records recoverable failures.
* `studies.py` obtains allow-listed public references, asks Qwen for an experiment design and implementation, records each attempt, and can resume after interruption. The supported proofs are stable top-k ranking and a one-step Python/Lua agent. Python training data contains labelled opening positions only.
* `prototypes.py` runs generated code in a separate Bubblewrap/seccomp process with CPU, memory, time, input, and output limits. The host creates observations, times candidate decisions, validates indices, executes games, and independently replays action tapes.
* `sources.py` restricts origins and identifiers, rejects redirects, records content hashes and provenance, and installs only reviewed pinned wheels. `library.py` indexes development findings and technical studies. `workspace.py` creates per-attempt local Git snapshots with hooks disabled and a fixed file allowlist.
* `store.py` uses a single-writer SQLite ledger with append-only events and idempotent records. `worker.py` recovers jobs, applies time and memory limits, and reports usage. `evaluate.py` owns deterministic development/held-out seed domains, paired games, Wilson intervals, discordant-pair sign tests, trace comparisons, and a 120-cell transfer screen.
* `train.py` supports a shared context-aware tactical reranker or small deck adapters trained from heuristic self-play. The dashboard already shows study records, source evidence, branch commits, worker health, and candidate outcomes.

## Implementation follow-through · 19 December 2026

The first implementation slice adds `planning.py`, a trusted-host planning adapter that accepts only detached public observations and reconstructs roots through Jackdaw's `Game.from_player_view`. Scenario seeds are derived from public bytes in a separate domain; the actual seed and live `Game` never enter planning. It samples multiple hypothetical futures, enumerates legal hand subsets and consumable targets, applies transitions to clones, exposes public observations, and returns only a selected action. Planning roots, transitions, hashes, legality and values are covered by active tests, including adversarial private-field checks.

The technical study schema now supports host-run progressive-widening UCT, PUCT, sampled expectimax, and bounded beam search. Candidate code supplies a rollout policy and optional sandboxed numeric leaf value; the host enforces world, depth, action, node, game-node, time and process memory budgets, validates the final action, and independently replays the game. Search telemetry includes generated transitions, decisions, elapsed search time, leaf evaluations, cache hits, and paired game runtime. Tight-budget tests ensure expectimax and beam compare each root action over the same number of sampled worlds.

Autonomy now requests a staged, complete hypothesis with alternatives, baseline, feasibility design, expected performance change, criteria, resource budget, useful references, expected information, and explicit difference from previous work. A development-only family portfolio supplies soft allocation shares and recent evidence; repeated comparisons spend a family-wise alpha budget. Dashboard views expose that allocation, the active hypothesis, paired confidence data, and search cost. The prompt is bounded without cutting the trailing instructions.

This is a feasibility foundation, not the full research programme. Planning leaf values can be authored by a sandboxed prototype, but direct state-value or policy training, search-generated replay data, neural batched GPU inference, MCTS tree reuse, explicit hidden-card probability models, adaptive/sequential stopping, independent seed escrow, and multi-job concurrent research are not implemented. Search node counts are generated state transitions; state enumeration, value calls, and runtime are reported separately where available. The portfolio score is a prioritization heuristic, not an estimate of expected win-rate gain.

## What the scientist can and cannot investigate

The existing typed policy language can tune action utilities, sampled worlds, a small tactical beam, shop mode, and a reranking network. Technical prototypes can now implement a one-step policy or provide rollouts and leaf values to the common multi-step planning protocol. Genuine UCT/PUCT, sampled expectimax, and beam search are available for feasibility and controlled comparisons. A planning candidate cannot directly fit or load a learned state-value model, reuse a tree between live decisions, or run GPU inference.

Research selection remains a Qwen choice, but it now receives adaptive development-only family shares and recent hypotheses/results, and must provide a complete staged proposal with a prior-work difference. Exact repeated completed questions are rejected unless the proposal is a replication. Allocation is a soft exploration heuristic; it does not yet combine measured runtime, confidence, implementation cost, or estimated improvement into a calibrated value-of-information model. Qwen can propose a novel family.

Evaluation is stronger than the old one-seed harness: cycles pair candidate and baseline on fixed development seeds, compute win-rate and paired-delta intervals, exact sign tests, and replayable tapes. Completed experiments apply a conservative sequential alpha-spending correction within a research family. Remaining statistical weaknesses include repeated deterministic development seeds, small feasibility samples, no adaptive/sequential stopping protocol, no independent seed escrow, and no per-cell controlled planning comparisons yet. Qualification data remains excluded from Qwen and training and this isolation must remain intact.

## Simulator and planning boundary

The repository does not contain a second Balatro simulator. `Arena` owns the live run and exposes `player_view`; `evaluate.py` owns the true game and seed. Jackdaw 1.3.0's inspected public API provides `Game.from_player_view(view, seed=...)`, `Game.clone()`, legal actions, `check`, `step`, player views, and a state hash. Its documented reconstruction uses visible fields and stand-ins for hidden information; a supplied new seed rebuilds the draw order. `clone()` is safe only after reconstructing a planning root from the view. Cloning `Arena.game`, passing a shadow derived from it, or passing the actual seed would violate the boundary.

The implemented adapter follows this design: it accepts only a detached observation, constructs roots from domain-separated hypothetical seeds, expands legal actions on cloned planning states, applies actions to those clones, and gives candidate code detached player views only. All sampled futures arise from those independent states. The actual RNG stream, actual seed, and live `Game` object do not enter the planning adapter or prototype input. Tests reject common private-state fields and confirm the prototype sandbox cannot import planning or simulator modules. This is an interface-boundary test, not a formal proof against all future Jackdaw observation fields; review the public observation schema when upgrading the pinned engine.

## Safety and reproducibility findings

The strongest existing controls are typed requests, separate prototype processes, no prototype network or filesystem access, independent host replay, a read-only source boundary, and non-promoting development jobs. The planning capability is narrowly host-driven. Candidate-reported scores remain advisory; the host computes outcomes, generated transitions, wall time and action validity. Tests compare reconstructed player-visible fields, check sampled futures are independent and deterministic, reject private-field payloads, and probe sandbox imports. The Jackdaw version remains pinned.

Crash recovery and resource sampling exist at the job level. The known one-coordinator/one-active-job limit, accumulated action tapes and checkpoints, lack of automatic disk cleanup, and missing stalled-stage visibility remain operational limits. Preserve evidence; monitor and report disk use rather than pruning it.

## Highest-value implementation sequence

1. Expand the planning protocol to collect search-generated replay data and fit shared policy/value models; compare against hand-written leaf values and the existing tactical reranker.
2. Add common sampled scenarios for repeated future chance decisions where the simulator API permits, then test scenario counts, risk-sensitive values, variance, action priors, and transposition reuse.
3. Implement paired per-deck/per-stake controlled comparisons and ablations for search budgets, rollout policies, and leaf evaluators. Require feasibility evidence before larger samples.
4. Extend the portfolio score to use runtime, confidence, unresolved limitations, and measured effects without training on held-out or final results. Add source-linked hypothesis relationships and explicit duplicate-job/stall reporting.
5. Measure peak memory and system CPU/GPU use for real jobs, set coordinator responsiveness limits, and improve safe resume/cancel reporting. Current planning prototypes stay CPU-only.
6. Freeze development, validation and qualification access policies; independently replicate promising candidates and only then run the operator-controlled final protocol. The 95% target remains unverified.

This audit is a baseline, not a claim that the design or proposed capabilities work. Each item must be tested before it is described as operational.
