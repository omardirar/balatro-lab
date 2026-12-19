# Research platform audit and milestone status

The baseline audit was performed at `8b9b554`. The live scientist was selecting repeated discard-weight trials on one configuration; process success alone did not establish research value. This milestone adds a technical study loop alongside that existing agent workflow.

| Boundary | Current capability | Remaining work |
|---|---|---|
| Qwen and workflow | Local Qwen can select a technical direction, design a study, request sources, assess alternatives, implement a prototype, and review measured results through validated schemas. Each stage and failed attempt is durable. | Expand research tracks and candidate agent/training interfaces; measure whether research planning improves over time. |
| Knowledge | SQLite FTS indexes source references and development study findings. Source results carry URLs, retrieval times, versions, licences where available, and content digests. Notebook ideas and findings persist separately from production results. | Add richer ranking and links among hypotheses, technologies, findings, and model versions. Evaluate embeddings only if FTS recall is inadequate. |
| Public research | Qwen requests allow-listed documentation, paper, repository, package, and pinned-commit sources through a reader service. Arbitrary URLs are not accepted. Repository archives are inspection data, never an execution path. | Broaden reviewed providers and coverage; keep compatibility, maintenance, hardware, security, and licence assessments evidence-linked. |
| Execution | Generated Python and Lua run in a CPU-only Bubblewrap/seccomp process with bounded memory, time, input, and output. The host owns game observations, legal actions, scoring, timings, and independent replay. | Add languages and frameworks only through isolated runtimes and measured use cases. Current study declarations intentionally support Python and Lua. |
| Workspaces | Each implementation attempt is copied into a separate local Git project with a fixed file allowlist, hooks disabled, and a recorded commit. | Build richer dependency and environment manifests, and a reviewed promotion workflow. Experimental branches cannot promote themselves. |
| Evaluation | Candidate agents receive the same observation/action interface and paired development seeds. Action indices are checked and action tapes independently replayed. Prototype results are excluded from incumbent selection and final results. | Broaden agent adapters, held-out protocols, and statistically powered comparisons. The 120-cell, per-deck Gold Stake goal is not demonstrated by this milestone. |
| Dashboard | The research programme view exposes study outcomes, sources, implementation attempts, and experiment branch commits. Existing mastery and game-win views remain separate. | Add technology assessments, active workspace resources, and richer resource/cost summaries as those records become available. |

## Reproducing the isolated live study

On the configured workstation with the local Qwen and research reader services available, run:

```bash
.venv/bin/python scripts/services.py probe --study
```

This creates a `data/probe-*` ledger and runs a one-shot worker in its normal service boundary, separate from the production ledger. The supervised demo asks Qwen whether `sortedcontainers.SortedList` can improve stable top-eight selection, reads official documentation and package metadata, installs only the pinned wheel into the prototype sandbox, benchmarks against built-in `sorted`, records its review, then starts a fresh process to retrieve that evidence and choose a next investigation. This path uses the live local Qwen and reader services rather than mocked success messages.

The recorded run evaluated 24 simulator opening positions and 5,232 scores. Median sandbox round-trip batch time was 2.376 ms for `SortedList` and 1.368 ms for built-in `sorted`; the candidate was rejected. Correctness included four explicit edge cases and stable tie ordering. This is evidence about that ranking microbenchmark, not a Balatro win-rate result. The event ledger records source digests, dependency hash, implementation failures, measurements, review, and later retrieval.

Run the focused checks with:

```bash
.venv/bin/python -m pytest tests/test_studies.py tests/test_autonomy.py tests/test_notebook.py tests/test_research.py tests/test_api.py -q
npm --prefix apps/dashboard test
npm --prefix apps/dashboard run build
```

The tests require the project's Bubblewrap/seccomp boundary and a local browser for the dashboard suite.

## Safety and scope

The prototype runner is not a host shell. It does not mount the production ledger, source tree, network, credentials, or incumbent checkpoints into candidate code. Dependency installation is restricted to reviewed, pinned wheels and happens in a private package mount. Public content is untrusted input. The reader only connects to fixed public origins and does not follow redirects.

This is a research-foundation milestone, not completion of the autonomous laboratory mission. It does not yet provide general C++/CUDA/JAX/Triton environments, a general-purpose agent adapter ecosystem, a meta-research optimiser, or validated 95% Gold Stake results. Those require separate hypotheses, isolated proofs of concept, and evidence before integration.
