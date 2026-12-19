# Architecture

## Initial audit

37cd2f8 tracked a placeholder uv package. d699856 preserves the pre-existing uncommitted API and drafts. The two local SQLite files share an unversioned schema. The old API mixed Pydantic and ORM classes, consumed results twice, assumed missing columns, flushed without committing and used reserved metadata. The tests required an external process or skipped. The server log confirms a failing ORM select. Simulator, apps, research, checkpoints and benchmark trees had no implementations. Historical drafts in archive are superseded.

## Dependency map

React → loopback FastAPI → SQLite queue and event history ← exclusive worker → Qwen via loopback Ollama and bounded experiment tools → Python policies and training → Jackdaw Rust extension. Live validation uses Jackdaw lockstep with BalatroBot via HTTP or an isolated RealMyth21 subprocess using the installed Lua code. Only the trusted runner handles actual seeds, observations and terminal statistics. Policies plan in independently sampled worlds. Evaluation results stay separate from development feedback.

## Trust boundaries and experimental method

The Python runner owns Arena, resets and scoring records. Arena wraps Jackdaw Game or LiveAdapter. The latter accepts a loopback BalatroBot or compatible backend. Lockstep checks the live result against a Rust shadow. Divergence bundles go under private data. Only the qualification referee compares debug RNG fields. No policy sees that stream, true game, seed, card sort ID, private key or ordered deck. Each run uses an independent secret to pseudonymize cards. The policy reconstructs its own Game from player_view, using independent planning seeds. Never replace this with a clone of the true engine.

Search enumerates legal 1–5 card subsets in existing order, scores a conservative roll bound, tries adjacent joker swaps, and prunes plays to a configurable beam. It compares them with selected discards under sampled draws and a second hand. It uses a six-blind discounted economy projection, scaling bonuses and legal purchases, pack and consumable actions. This is a heuristic planner. The 10 input features in search.py summarize resources, estimated value, action size and type. The small shared PyTorch network learns search choices by cross-entropy and terminal win or capped ante targets by binary cross-entropy. Its two heads rerank alternatives on CPU. CUDA training is sequential with Ollama, uses two Torch threads and a 20% allocator cap. Auto mode requires 3 GiB free. Simulation runs in up to six CPU processes, one game per task.

## Scientist and tools

The coordinator supplies Qwen with an architecture excerpt, incumbent, recent completed findings for its objective/deck/stake and a tentative next idea. It uses the local Ollama chat route, a typed JSON schema, a fixed inference seed and program validation with error feedback. Qwen chooses compare or train_and_compare, writes rule code, selects beam width, samples and reserve, then reviews paired outcomes. It can change utility expressions using ante, cash, jokers, hands, discards, constants up to 20, addition, subtraction, multiplication and binary min/max. Conditions are early, late, poor, rich or always. Early ends at ante 3 and poor means below $10. The interpreter caps syntax size and effects. It has no shell, arbitrary imports, file access or network capabilities. The program, prompts, responses, repairs, regression output, scores, conclusions and next idea are durable events. The host runs tests and comparisons. Machine decisions ignore prose. Promotion changes the next incumbent for this stratum only after a successful completed cycle. Rejected edits remain inspectable. A review is a model opinion.

Technical planning studies add a distinct protocol: the host reconstructs independent planning roots from a player-visible observation with new hypothetical seeds, enumerates legal actions, applies them to cloned sampled states, and returns only detached observations to the prototype process. The host owns progressive-widening UCT/PUCT, sampled expectimax or bounded beam expansion; prototype code supplies only a rollout choice and optional bounded numeric leaf estimate. Search results are advisory. The trusted host executes the selected root action, checks it against the live game's legal actions, and independently replays the final tape. Planning budgets count generated transitions per decision and per game; process CPU and memory limits remain in force.

## Storage, recovery and limits

The existing catalogue and executable jobs are separate. The default catalogue is data/catalog.db. DATABASE_URL may specify a local async SQLite catalogue. Legacy tables gain missing columns on startup. The originally discovered databases were left in place. data/research.db uses SQLite user_version 1 with transactional initialization and BEGIN IMMEDIATE claims. Job status, retry time, attempts, schedule and heartbeat are mutable. Events carry immutable JSON payloads with update and delete triggers. State transitions and error evidence commit together. Task IDs can only reference existing parents. Failure blocks descendants. Priority runs from 0 to 5, highest first, then FIFO. The coordinator holds an exclusive file lock. It terminates orphaned job groups after checking process identity, retries interrupted jobs with backoff and enforces wall time and 16 GiB aggregate RSS. The launcher also caps the service cgroup at 18 GiB and seven CPU equivalents. Exhausted cycle failures pause scheduling. A manual stop does not erase evidence.

LAB_HOME isolates a run tree. The default is data in this checkout. Checkpoints have unique names, atomic publication and SHA-256 digests. Resume verifies weights and restores optimizer and epoch. Evaluation skips recorded seed/side pairs. Source hashes must still match. Interrupted dataset generation can replay games. To back up consistently, pause scheduling, let jobs drain, stop both services and copy the complete private data tree to protected storage. Keep backups of previous versions.

## API

The full local API binds 127.0.0.1:8765 and serves the React app at /lab/. It includes job and catalogue APIs and is intended for the workstation. OpenAPI and documentation routes are disabled.

A second ASGI app is available only over a private Unix socket. The LAN gateway accepts browsers from the configured IPv4 home subnet on the Wi-Fi interface, serves the built dashboard, and forwards a positive list of `/api/lab` routes to that socket. It discards cookies, authorization and proxy headers, fixes the upstream host, and rejects unlisted API paths and non-JSON responses. The narrow app provides experiment summaries and details, development event pages, aggregate matrices, memory, notes, digests, Qwen explanations, health, bounded job controls and autonomy scheduling. Final seeds and event streams are not returned by public detail routes; final aggregates are available only in their dedicated experiment view and matrix.

Mutations require a same-origin browser request and an explicit action header. Pangolin is the only remote authentication layer. The direct LAN surface intentionally trusts every client in the configured home IPv4 subnet; LAN devices can operate its controls without Pangolin. Never expose the full loopback API, Ollama or the Unix socket through the tunnel.

| Method and path | Use |
| --- | --- |
| GET /health, /api/monitor | Catalogue health, recent jobs, schedule, heartbeat and device telemetry |
| POST /api/jobs | Submit a Spec. Kinds are cycle, benchmark, train and final. Set priority, after, delay in seconds, timeout, retries, workers, games, stake, deck, objective, epochs, device and lr as needed |
| GET /api/jobs | Recent jobs, with before for older pages |
| POST /api/jobs/{id}/stop | Cancel a queued or running job |
| POST /api/autonomy | A cycle Spec enables periodic dispatch when idle. JSON null pauses it. Delay sets the idle interval |
| GET /api/events | Query by job, kind, before and limit up to 500. Use proposal, protocol, game, checkpoint, results, finding, retry or failed |
| GET /api/models, POST /api/models/{job}/evaluate | List recent immutable model versions and queue a benchmark with the matching objective |
| /api/agents/, /api/tasks/, /api/experiments/, /api/benchmarks/ | Manual catalogue records. Use jobs for real execution |

The separate LAN console uses `/api/lab/overview`, `/api/lab/experiments`, `/api/lab/models`, `/api/lab/matrix`, `/api/lab/notes`, `/api/lab/memory`, `/api/lab/digests`, `/api/lab/conversation` and `/api/lab/health`, plus explicit `/api/lab/control/*` actions. Its exact allowlist is in `src/balatro_lab/httpguard.py`.

### Paired protocol v1

The versioned seed function in evaluate.py uses distinct T, D and H prefixes with fixed SHA-256 suffixes. Tests cover uniqueness across 384 seeds. Self-play is T only, adaptive research is D only. The same D prefixes recur. Never sum those samples as independent runs. The final gate accepts a named frozen model or incumbent, a declared deck, 128 H seeds and stake 8. It compares against greedy play. Final events do not feed Qwen memory. Keep the final gate operator-only and freeze the complete test design in advance. A small per-deck exercise cannot establish the cross-deck target.

Gold uses win probability through ante 8. Endless continues to loss and uses terminal ante. Scores, peak, per-ante totals, cash, builds, Joker co-occurrence and individual action tapes supplement these metrics. Report 95% Wilson intervals for win rates and exact two-sided paired sign tests, excluding ties. A positive mean delta and more better than worse pairs at p below .05 permit provisional retention. Repeated development tests are exploratory. Neither retention nor training loss establishes superiority. Trials exceeding the step cap fail instead of becoming losses.
