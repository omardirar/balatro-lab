import React, { useState } from "react";
import { Microscope } from "lucide-react";
import { usePage } from "./api";
import { Panel, Link, Pager, Facts, fmt, title, Badge, date } from "./shared";

export function Programme({ live }) {
  const [q, set] = useState("");
  const [query, submit] = useState("");
  const page = usePage(
    "programme",
    { q: query, limit: 5 },
    live.revision + ":" + live.state?.experiment?.kind,
  );
  const allocation = page.data?.portfolio;
  return (
    <Panel icon={Microscope} title="Technical programme">
      {live.state?.plan && (
        <details open>
          <summary>
            {live.state.mode === "running" ? "Active direction" : "Last direction"}
            {" · "}
            {title(live.state.plan.family || "strategy")} · {live.state.plan.stage}
            {" · "}{live.state.plan.subtrack}
          </summary>
          <strong>{live.state.plan.question}</strong>
          <p>{live.state.plan.hypothesis}</p>
          <p className="muted">{live.state.plan.prior_difference}</p>
          {live.state.experiment && (
            <p>
              Job #{live.state.experiment.job} · {title(live.state.experiment.kind)}
              {live.state.experiment.progress != null
                ? ` · ${fmt(live.state.experiment.progress * 100, 0)}%`
                : ""}
            </p>
          )}
        </details>
      )}
      {allocation && (
        <details>
          <summary>
            Adaptive allocation · suggested next: {title(allocation.recommended)}
          </summary>
          <p className="muted">
            Development evidence only · {allocation.history_count} proposals ·
            shares are exploration priorities, not performance estimates.
          </p>
          {Object.entries(allocation.families)
            .sort((a, b) => b[1].share - a[1].share)
            .map(([family, item]) => (
              <div key={family}>
                <div className="row">
                  <strong>{title(family)}</strong>
                  <span>{fmt(item.share * 100, 1)}%</span>
                </div>
                <progress max="1" value={item.share} aria-label={`${family} allocation`} />
                <p className="muted">
                  {item.planned} planned · {item.completed} completed ·
                  {" "}{item.measured_positive} promising · {item.measured_regression} regressions ·
                  {" "}{item.uncertain} uncertain · {item.failed} failed
                </p>
              </div>
            ))}
          <strong>Recent hypotheses</strong>
          {allocation.recent?.slice(0, 8).map((item) => (
            <p key={item.job}>
              <Link job={item.job}>#{item.job}</Link> · {title(item.family)} · {title(item.status)}
              <br />
              {item.question}
            </p>
          ))}
        </details>
      )}
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          submit(q.trim());
        }}
      >
        <input
          value={q}
          type="search"
          maxLength={160}
          onChange={(e) => set(e.target.value)}
          placeholder="Search source and studies"
          aria-label="Search technical evidence"
        />
        <button>Search</button>
      </form>
      {query && page.data && (
        <>
          {!page.data.matches.length && <p>No indexed matches.</p>}
          {page.data.matches.map((m) => (
            <details key={m.ref}>
              <summary>
                {title(m.category)} · {m.ref}
              </summary>
              <pre>{m.text}</pre>
              <Link job={m.job} />
            </details>
          ))}
        </>
      )}
      {Object.entries(page.data?.tracks || {}).map(([name, t]) => (
        <details key={name}>
          <summary>
            {name} · {t.studies} studies · {fmt(t.seconds, 1)} s
          </summary>
          <Facts
            items={{
              "Review eligible": t.reviewable,
              Failed: t.failures,
              "Repeated questions": t.repeated_questions,
            }}
          />
        </details>
      ))}
      {page.items.map((s) => (
        <article key={s.id}>
          <div className="row">
            <Link job={s.id}>
              {s.track || "Study"} #{s.id}
            </Link>
            <Badge>{title(s.disposition || s.status)}</Badge>
          </div>
          <strong>{s.question}</strong>
          <p className="muted">
            {[
              s.protocol,
              s.language,
              s.dependency === "none" ? null : s.dependency,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {s.conclusion && <p>{s.conclusion}</p>}
          {s.next && <p>Next · {s.next}</p>}
        </article>
      ))}
      <Pager page={page} />
    </Panel>
  );
}
export function Study({ data: s }) {
  const d = s.study_design,
    r = s.study_result,
    v = s.study_review,
    p = s.study_protocol;
  return (
    <>
      <Facts
        items={{
          Configuration: `${title(s.spec?.deck)} · ${title(s.spec?.objective)} · stake ${s.spec?.stake}`,
          Track: d?.track,
          Protocol: title(d?.protocol),
          Algorithm: title(d?.algorithm),
          Language: title(d?.language),
          Workspace: p?.workspace,
          Dependency: s.dependency
            ? s.dependency.package +
              " " +
              s.dependency.version +
              " · " +
              s.dependency.licence
            : d?.dependency,
        }}
      />
      {d && (
        <details>
          <summary>Design and success criteria</summary>
          <p>{d.intervention}</p>
          <p>{d.success}</p>
          <p>{d.failure}</p>
          <pre>{p?.contract}</pre>
          <pre>{p?.baseline}</pre>
        </details>
      )}
      {s.direction && (
        <details>
          <summary>Pre-registered research proposal</summary>
          <p><strong>Hypothesis</strong> · {s.direction.hypothesis}</p>
          <p><strong>Baseline</strong> · {s.direction.baseline}</p>
          <p><strong>Alternatives</strong> · {s.direction.alternatives?.join("; ")}</p>
          <p><strong>Minimal prototype</strong> · {s.direction.prototype}</p>
          <p><strong>Evaluation</strong> · {s.direction.evaluation}</p>
          <p><strong>Success / failure</strong> · {s.direction.success_criteria} / {s.direction.failure_criteria}</p>
          <p><strong>Resource budget</strong> · {s.direction.resource_budget}</p>
          <p><strong>Expected improvement</strong> · {s.direction.expected_improvement}</p>
          <p><strong>Expected information</strong> · {s.direction.expected_information_gain}</p>
          <p><strong>Prior difference</strong> · {s.direction.prior_difference}</p>
          {s.direction.references?.length > 0 && (
            <p><strong>References</strong> · {s.direction.references.join("; ")}</p>
          )}
        </details>
      )}
      {r && (
        <>
          <strong>Host measurements</strong>
          {r.failed ? (
            <p role="alert">No valid benchmark. See implementation failures.</p>
          ) : (
            r.speedup && (
              <Facts
                items={{
                  "Baseline batch": fmt(r.baseline / 1e6) + " ms",
                  "Candidate batch": fmt(r.candidate / 1e6) + " ms",
                  "Speed ratio": fmt(r.speedup) + "×",
                  Positions: r.positions,
                  Scores: r.scores,
                  "Edge cases passed": r.tests,
                }}
              />
            )
          )}
          {r.candidate?.n && r.baseline?.n && (
            <Facts
              items={{
                Metric: r.metric,
                Pairs: r.candidate?.n,
                "Baseline wins": `${r.baseline?.wins}/${r.baseline?.n}`,
                "Candidate wins": `${r.candidate?.wins}/${r.candidate?.n}`,
                "Mean ante (baseline / candidate)": `${fmt(r.baseline?.mean_ante, 2)} / ${fmt(r.candidate?.mean_ante, 2)}`,
                "Mean score (baseline / candidate)": `${fmt(r.baseline?.mean_score, 0)} / ${fmt(r.candidate?.mean_score, 0)}`,
                "Baseline 95% CI": r.baseline?.ci95?.map((x) => fmt(x * 100, 1)).join("–") + "%",
                "Candidate 95% CI": r.candidate?.ci95?.map((x) => fmt(x * 100, 1)).join("–") + "%",
                "Paired delta": r.metric === "won" ? `${fmt(r.delta * 100, 1)} pp` : fmt(r.delta, 2),
                "Paired 95% CI": r.delta_ci95
                  ? r.delta_ci95
                      .map((x) => r.metric === "won" ? `${fmt(x * 100, 1)}%` : fmt(x, 2))
                      .join("–")
                  : "Unavailable: zero observed paired variance",
                "Paired better / worse": `${r.better}/${r.worse}`,
                "Paired sign p": fmt(r.sign_p, 4),
                "Adjusted p": fmt(r.multiplicity?.adjusted_p, 4),
                "Family tests": r.multiplicity?.comparisons,
                "Changed traces": r.different_traces,
              }}
            />
          )}
          {r.search && (
            <Facts
              items={{
                Algorithm: title(r.search.algorithm),
                "Search decisions": r.search.decisions,
                "Budget fallbacks": r.search.fallbacks,
                "Search simulations / samples": r.search.simulations,
                "Generated state transitions": r.search.nodes,
                "Nodes per decision": fmt(r.search.nodes_per_decision, 1),
                "Leaf value evaluations": r.search.leaf_evaluations,
                "Value evaluations per decision": fmt(r.search.leaf_evaluations_per_decision, 1),
                "Cached value evaluations": r.search.value_cache_hits,
                "Decisions per second": fmt(r.search.decisions_per_second, 1),
                "Search seconds": fmt(r.search.seconds, 2),
              }}
            />
          )}
          <p>
            {r.failed ? "No valid measurement" : r.speedup
              ? "Runtime benchmark · Cannot become a player"
              : s.decision || "Development measurement"}
          </p>
        </>
      )}
      {v && (
        <>
          <strong>Qwen’s interpretation · {v.confidence} confidence</strong>
          <p>{v.conclusion}</p>
          <p>{v.uncertainty}</p>
          <p>{v.contradiction_or_limit}</p>
          <strong>Next investigation</strong>
          <p>{v.next_hypothesis}</p>
          <p>{v.priority_reason}</p>
        </>
      )}
      {s.assessment?.alternatives.map((a) => (
        <details key={a.technology}>
          <summary>{a.technology} · Assessment</summary>
          {Object.entries(a)
            .slice(1)
            .map(([k, x]) => (
              <p key={k}>
                <strong>{title(k)}</strong> · {x}
              </p>
            ))}
        </details>
      ))}
      {s.sources.map((a) => (
        <details key={a.number}>
          <summary>
            Source {a.number} · {a.key}
          </summary>
          <p>{a.url || a.error}</p>
          <p>
            {date(a.retrieved)} · {a.version} · {a.licence}
          </p>
          <pre>{a.sha256}</pre>
          <pre>{a.excerpt}</pre>
        </details>
      ))}
      {s.branches?.map(b=><p key={b.name}>Branch · {b.name} · {b.commit.slice(0,12)}</p>)}
      {s.attempts.map((a, i) => (
        <details key={i}>
          <summary>
            Revision {a.attempt + 1} ·{" "}
            {a.error ? "Failure" : a.sha256.slice(0, 12)}
          </summary>
          <pre>{a.error || a.source}</pre>
        </details>
      ))}
      <details>
        <summary>Lock and raw measurements</summary>
        <pre>{JSON.stringify([s.dependency, p, r], null, 2)}</pre>
      </details>
    </>
  );
}
