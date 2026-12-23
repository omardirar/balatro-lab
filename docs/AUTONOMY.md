# Running autonomous research

The worker can promote built-in programs with or without trained weights, sandboxed Python or Lua agents, and host planners with sandboxed Python callbacks. Gold and Endless maintain separate incumbents. Promotion is enabled by default for research started through the autonomous controller. Manual trials, timing studies, requests to replicate an earlier pair and final evaluations cannot switch the active player.

## How selection works

The model proposes a question and executable change. The host pins the active player, records the proposal and evaluates a pair of immutable manifests. Each manifest covers the objective, program or source, weights or fitted data, declared dependencies, planning settings, runtime versions, relevant host code and resource limits. A version change requires fresh evaluation. The selected player continues to run through the same adapter. Generated code always stays inside its disposable CPU sandbox, including during subsequent comparisons and monitoring.

| Stage | Host decision |
| --- | --- |
| Screen | Require regression checks, verified legal trajectories, at least eight pairs, a changed action tape and acceptable runtime. Survival can justify more investigation when wins tie. |
| Controlled comparison | Play at least 32 new pairs. Require at least 2 percentage points of win-rate gain for standard games or 0.25 terminal antes for Endless. For multiple built-in changes, record leave-one-out comparisons. Treat isolated implementations as a whole. |
| Confirmation | Run 128 fresh pairs of the exact same players. The minimum effect must hold. Test paired wins for standard games and paired mean ante via sign flips for Endless. Confirmation number k gets 0.05 divided by k(k+1) across the ledger. The empirical pilot forecast is advisory. |
| Transfer | Run four independent pairs for each of 120 cells, equally weighted. Use this fixed first block for the pooled interval. Give every Gold deck and potentially adverse cells 16 extra pairs. Require a positive pooled lower endpoint, nonnegative mean Gold change and no losses outside the margin or unresolved loss intervals. Margins are 10 percentage points or 0.5 antes. |
| Activation | In the job completion transaction, reconcile evidence counts, identities, passed checks, incumbent, session, mode and withdrawals. Append the new reference and preserve the previous version. |
| Monitoring | Run 16 new paired games before further proposals. Withdraw automatically on a significant regression, budget failure, invalid version or exhausted monitoring retries. Restore the newest eligible predecessor or the default reference. |

After a successful monitoring batch the host also runs a fixed one-game-per-deck Gold Stake comparison against the two-sample program. The dashboard groups this trend by objective and runtime. Its repeatedly used seeds are excluded from proposal inputs and selection.

A zero-variance sample has no estimated interval. A constant pooled change must be positive to pass. A sparse screen can miss real losses. In particular, tied cells provide little assurance. Treat all these decisions as development evidence. Cost limits include a 1,800-action ceiling, 180 seconds per measured game and a mean candidate cost at most ten times the larger of the baseline time and one second. Built-in times use batch elapsed time scaled by effective parallelism. Planning falls back to the bounded zero-sample rule when its remaining nodes cannot fund a decision. An incomplete game cannot supply a win.

A technical study can finish with no valid measurement after four attempts. It remains a failed study. A missing model interpretation leaves valid host measurements intact. The planner can use a promising prior candidate as the starting point of a descendant through matching parent and evidence job IDs. The comparison always uses the current active baseline. Explicit replications require a frozen pair for gameplay. Older results remain readable.

## Controls and recovery

Use **Start research** to enter the autonomous loop. **Pause** lets current work drain and prevents the next claim. **Resume** restores admissions. **Stop** cancels the current autonomous job and clears the legacy recurring schedule, preserving independent manual jobs and completed evidence. A repeated Stop is safe. While stopped, changing promotion mode does not start the worker.

```bash
.venv/bin/python -m balatro_lab.incumbent --mode observe
.venv/bin/python -m balatro_lab.incumbent --mode auto
.venv/bin/python -m balatro_lab.incumbent JOB_ID
```

Observation runs the same checks and withholds activation. Re-enabling automatic mode requires a new qualifying comparison. The third command withdraws an eligible job. Look at **Overview** for the 24-hour recap, last change, mode and active versions. **Experiments** shows the stage decisions, actual cost, measured effects, uncertainty and transfer evidence. Timing studies have separate units. The ledger records source and model digests. Keep its contents private.

Three consecutive failed planning or exhausted study attempts trigger an actionable pause. Admissions require 2 GiB free space. An active job stops below 1 GiB, after 15 minutes without stage progress or above 16 GiB sampled RSS. The daily admission limit is 22 recorded worker hours per UTC day. A running job can finish past this limit. An autonomous job with saved progress can continue for up to five additional two-hour slices before normal retry handling. Monitoring and unfinished gates take priority over new proposals. Check the recorded error and the private worker log before resuming. An invalid active version is withdrawn during the next admission check.

## Workstation rollout

Use the installed Linux user services described in [the README](../README.md). Before replacing a working installation, pause admissions, drain the active experiment, stop the services and keep the prior revision. Avoid changing a running checkout. Run the snapshot tool against the existing data directory from a checkout that has the new scripts. Pick a private path on a filesystem with space for the copy.

```bash
.venv/bin/python scripts/snapshot.py "$HOME/balatro-before-update"
.venv/bin/python scripts/snapshot.py "$HOME/balatro-before-update" --verify
.venv/bin/python scripts/snapshot.py "$HOME/balatro-before-update" --restore "$HOME/balatro-restore-test"
```

The snapshot includes SQLite backups, artifacts and study history. It excludes transient locks, sockets and disposable probe, demo and drill directories. Restoration requires a new directory. The tool never deletes research data. Keep archive copies outside the checkout. For recovery, stop services, preserve the failed tree and restore a verified matching data directory and application revision together.

After installing the locked dependencies, building the dashboard and qualifying the simulator, run the following from the repository root. The default check includes the native isolation tests, live model and study probes and a recovery drill. The portable option only runs checks that work without the Linux isolation facilities.

```bash
scripts/check.sh --portable
scripts/check.sh --native
.venv/bin/python scripts/services.py probe --profile
.venv/bin/python scripts/services.py probe --soak-hours 72
.venv/bin/python scripts/services.py install
```

Set CHROMIUM_PATH if the Chromium executable lives outside /usr/bin/chromium. Run one probe at a time. Each managed probe creates a separate private data directory, copies the engine report and any local model settings, and uses the worker sandbox. It still shares the workstation, inference and reader services. The profile compares identical trajectories with 1, 3 and 6 workers, including replay, and runs matched small CPU and CUDA fits. Compare repeated runs before changing defaults.

The soak drains pending work and monitoring, checks the database and promotion evidence, and writes soak.json. No promotion is required. The controller reports the last seven days of worker time against suggested shares of 50% discovery, 30% validation and 20% diagnostics. Mandatory checks always take priority. A durable pause or zero measurements requires investigation. The portable fault tests cover unavailable planning, invalid or interrupted work, runtime drift, duplicate controls, low disk, stale parents and rollback. Also check service restart, logout behaviour and sustained memory and storage growth on the real host. Resume production only after reviewing probe output. The optional LAN service is separate.

## Model and training experiments

Keep Qwen 3.5 9B as the initial local model. The optional data/models.json can select an installed model per role from the fixed allowlist. An example configuration follows.

```json
{"planner":"qwen3.5:9b","coder":"qwen2.5-coder:7b","reviewer":"qwen3.5:4b","warm":false}
```

Warm mode requests 45 seconds of residency on direction, design and assessment calls. Other structured calls request unloading after use. Benchmark the same development requests across available models while research is paused.

```bash
.venv/bin/python scripts/profile_models.py --limit 40 --model qwen3.5:9b --model qwen3.5:4b --model qwen2.5-coder:7b
```

The profiler prints selected request IDs, a suite digest, model digests, timing, duplicate responses and schema validity. It never executes replies. Inspect executable study success, repairs and verified effects per workstation hour in real trials before choosing a replacement.

Universal training uses 270 game assignments across all cells with distinct training seeds within each job. It keeps at most 12 examples per game and reserves whole games for validation after the first full pass. Continuation labels score alternative moves under shared hypothetical draws, including shop and pack choices. Logged validation accuracy measures agreement with those targets. Compare policy, value and combined reranking on matched seeds. Whole-game outcomes decide promotion.

## Evidence and qualification

A diagnostic run of fixed built-in programs on 23 December 2026 used one matched game per deck and stake, with seeds M1000000 through M1000119 in deck-major order and scenario a11ce. All 360 action tapes replayed. No generated policy or production ledger participated.

| Program | Wins | Mean ante | Actions |
| --- | ---: | ---: | ---: |
| Zero samples, discard off | 0/120 | 2.13 | 4,669 |
| Zero samples, discard always | 0/120 | 2.68 | 7,087 |
| Two samples, discard always | 0/120 | 3.13 | 8,963 |

This supports retaining the two-sample development reference. It establishes no win-rate improvement.

Final qualification remains an explicit operator action. The host freezes the pair and settings, issues a fresh private 128-game Gold Stake block and reuses that block only on recovery of the same job. Qualification results stay outside adaptive evidence. A 128-game observation does not establish a simultaneous 95% win-rate guarantee on all decks. Pre-register the full independent study, confidence procedure and stopping rule separately.
