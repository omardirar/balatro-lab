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
  return (
    <Panel icon={Microscope} title="Technical programme">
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
          Track: d?.track,
          Protocol: title(d?.protocol),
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
          <p>
            {s.review_request?.status ||
              (r.reviewable
                ? "Eligible for review"
                : "Integration withheld")}{" "}
            · Experimental only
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
