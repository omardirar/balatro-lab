# Advanced Balatro research portfolio

The scientist chooses work from evidence, not from a fixed winning algorithm. The host tracks development outcomes by family and supplies an adaptive allocation recommendation. A new family remains available when the existing taxonomy misses a useful idea. A promising result moves through replication, ablation, transfer, and independent qualification; a Qwen review alone cannot qualify or promote it.

## Research families

| Family | Questions and alternatives |
|---|---|
| Search | Compare UCT and PUCT MCTS, sampled expectimax, beam search, progressive widening, transposition handling, tree reuse, and rolling horizons. Test guided rollouts, exact tactical leaf scoring, sampled chance outcomes, and budget allocation by phase. |
| Rollout | Compare the existing heuristic, learned policy, randomized legal policy, and search-guided rollouts. Measure decision quality and cost with identical search budgets. |
| Value learning | Train a state or action-value model from paired outcomes, offline action tapes, self-play, imitation, or search-generated targets. Compare learned leaf values with exact terminal results and simple progress baselines. |
| Policy learning | Compare imitation, offline learning, search-improved labels, and practical self-play. Keep one deck/stake-aware shared policy as the default; test adapters only as residual improvements. |
| Evolution | Compare evolutionary strategies, genetic mutation, population-based training, feature discovery, and ensembles. Freeze evaluation seeds after development and replicate every apparent gain on new paired seeds. |
| Hybrid | Combine exact tactical scoring with search, learned priors or values, adaptive computation, and deck/stake-aware choices. Ablate every added component. |
| Representation | Test compact public-state features, card/action encodings, action grouping, caching, state hashes, and transposition tables. Preserve the distinction between public observations and sampled hidden state. |
| Evaluation | Improve paired development protocols, sequential stopping, confidence intervals, cross-deck transfer screens, variance analysis, and multiple-comparison control. Development and validation results do not replace qualification. |
| Runtime | Measure Rust/Python orchestration, CPU parallelism, batched inference, GPU use, caching, memory, and Qwen responsiveness. Add dependencies only after a controlled benefit is shown. |
| Transfer | Test cross-deck and cross-stake generalisation, adaptive training coverage, curricula, and held-out configuration regressions. Gold Stake and Endless remain separate objectives. |
| Strategy | Investigate score tactics, hand selection, shops, economy, consumables, deck/stake mechanics, and build specialization. Label policy-weight edits as strategy experiments, not new architectures. |
| Novel | Allow a scientist-proposed family with a concise definition and an explicit reason existing tracks do not cover it. |

## Algorithm questions

### MCTS

Test genuine UCT and PUCT selection over future decision nodes, not an algorithm label on a one-step score. Compare guided rollout policies, learned or exact leaf evaluation, root reuse, and action priors. Balatro's large action space needs progressive widening or justified action grouping. Chance is sampled only in independently reconstructed planning worlds. Measure how many simulations change a root decision and whether strength improves per millisecond.

### Expectimax

Compare exact shallow lookahead where tractable with sampled expectimax across independent futures. Report the number of future worlds, decisions, and chance samples separately. Distinguish known public cards, hidden cards represented by a public deck multiset, and stochastic rolls. Test risk-neutral and risk-sensitive leaf values separately.

### Beam and rolling horizon

Compare fixed and adaptive widths, action ordering, public-state deduplication, transposition tables, and exact tactical evaluation at leaves. Use receding-horizon execution: choose the first action, observe the actual next state, and search again. Do not treat an entire hidden future as known when selecting a current action.

### Learning and population methods

Compare policy priors with value estimates rather than assuming either replaces exact scoring. Candidate data may come from training splits, development self-play, or search, never held-out validation or qualification. Population methods must use paired seed blocks and a separate final confirmation set so selection among many candidates does not turn lucky seeds into policy improvements.

## Proposal and experimental progression

Each proposal records a research question, falsifiable hypothesis, existing baseline, at least two alternatives, literature or implementation references where useful, a minimal prototype, evaluation method, success and failure criteria, resource budget, expected information if it fails, and the difference from prior work.

1. **Feasibility:** validate legal actions, information boundaries, algorithm behavior, reproducible measurements, and a strict runtime budget on a small sample.
2. **Controlled comparison:** compare against a pinned baseline with paired development seeds and common sampled planning scenarios. Report win/ante outcomes, paired differences, confidence intervals, traces, runtime, decisions per second, nodes or simulations, memory, and training/evaluation cost.
3. **Ablation:** remove one component at a time and vary search, rollout, model, and compute budgets.
4. **Generalisation:** evaluate all relevant decks and stakes; show each cell and identify regressions. Keep Endless results separate from Gold Stake wins.
5. **Qualification:** freeze candidate and protocol before the operator-run held-out study. Do not expose final qualification records to Qwen or training.

Use sequential evaluation only with a declared stopping rule. Keep an experiment registry and report the number of candidates tried. Use replication and independent seed blocks before claiming superiority. Failed work remains searchable evidence, including its reason for failure.

## References to seed proposals

* Kocsis and Szepesvári, [Bandit Based Monte-Carlo Planning](https://aima.cs.berkeley.edu/~russell/classes/cs294/s11/readings/Kocsis%2BSzepesvari%3A2006.pdf), introduces UCT for Monte Carlo planning.
* Silver et al., [Mastering the game of Go without human knowledge](https://www.nature.com/articles/nature24270), combines policy/value learning with tree search and self-play.
* Schrittwieser et al., [Mastering Atari, Go, chess and shogi by planning with a learned model](https://www.nature.com/articles/s41586-020-03051-4), motivates learned planning components; its model-learning cost is a research question for Balatro, not an assumed fit.
* Jaderberg et al., [Population Based Training of Neural Networks](https://arxiv.org/abs/1711.09846), motivates population and schedule search under a fixed compute budget.

These references identify methods to investigate; they do not establish that a method will help Balatro.
