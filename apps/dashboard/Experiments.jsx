import { Study } from "./Programme";
import React, { useState, useEffect } from "react";
import { FlaskConical, GitCompare, ArrowLeft } from "lucide-react";
import { usePage, useQuery } from "./api";
import {
  configFilters,
  Filters,
  Panel,
  Link,
  Facts,
  Badge,
  Pager,
  title,
  config,
  objective,
  model,
  fmt,
  pct,
  ci,
  date,
} from "./shared";
function Comparison({ result: r }) {
  const rows = [
    ["Win rate", (s) => pct(s.win_rate)],
    ["95% Wilson interval", ci],
    ["Wins", (s) => s.wins + " / " + s.n],
    ["Mean ante", (s) => fmt(s.mean_ante)],
    ["Best ante", (s) => fmt(s.max_ante)],
    ["Mean score", (s) => fmt(s.mean_score)],
    ["Peak hand", (s) => fmt(s.peak)],
  ];
  return (
    <>
      <div className="compare">
        <div>
          <strong>Metric</strong>
          <strong>Baseline</strong>
          <strong>Candidate</strong>
        </div>
        {rows.map(([name, format]) => (
          <div key={name}>
            <small>{name}</small>
            <span>{format(r.baseline)}</span>
            <b>{format(r.candidate)}</b>
          </div>
        ))}
      </div>
      <Facts
        items={{
          "Paired outcomes":
            r.better +
            " better · " +
            r.worse +
            " worse · " +
            (r.candidate.n - r.better - r.worse) +
            " tied",
          "Changed traces": r.different_traces,
          "First changed move": r.diagnostics?.first_change ? r.diagnostics.first_change.from + " → " + r.diagnostics.first_change.to : null,
          "Mean round change": fmt(r.diagnostics?.round_delta),
          "Candidate seconds per game": fmt(r.timing?.candidate),
          "Paired interval": r.delta_ci95?.map(x => r.metric === "won" ? pct(x) : fmt(x)).join(" to ") || "Unavailable",
          "Decision test": r.test,
          "Decision p": fmt(r.mean_p ?? r.sign_p,6),
          "Family adjusted p": fmt(r.multiplicity?.adjusted_p,6),
          "Sign test p": r.sign_p < 0.00001 ? "< 0.00001" : fmt(r.sign_p, 5),
          [r.metric === "won" ? "Win rate change" : "Ante change"]:
            r.metric === "won" ? fmt(r.delta * 100) + " pp" : fmt(r.delta),
        }}
      />
      {r.transfer && (
        <p>
          Transfer screen · {r.transfer.configurations} configurations ·{" "}
          {r.transfer.negative_cells.length} declined
        </p>
      )}
    </>
  );
}
function Transfer({ data, objective }) {
  const format = x => objective === "gold" ? fmt(x * 100, 2) + " pp" : fmt(x, 2);
  return (
    <details>
      <summary>Transfer evidence</summary>
      <Facts items={{
        "Pooled change": format(data.pooled_delta),
        "Gold change": format(data.gold_delta),
        "Cells rechecked": data.rechecked,
        "Outside margin": data.negative_cells?.length,
        "Unresolved": data.unresolved_cells?.length,
      }} />
      <p>Gold Stake · paired changes by deck</p>
      {Object.entries(data.gold_by_deck || {}).map(([deck, r]) => (
        <div className="row" key={deck}>
          <span>{title(deck)} · {r.pairs} pairs</span>
          <small>{format(r.delta)} · {r.ci95?.map(format).join(" to ") || "Interval unavailable"}</small>
        </div>
      ))}
    </details>
  );
}
function Trace({ job, game }) {
  const trace = useQuery(
    "experiments/" + job + "/events?limit=1&before=" + (game.event + 1),
  );
  const event = trace.data?.items[0];
  return (
    <div>
      <p>
        {game.side} · {game.seed} · {game.won ? "Won" : "Lost"} · Ante{" "}
        {game.ante}
      </p>
      <strong>Jokers</strong>
      <p>
        {game.build.map((k) => title(k.replace(/^j_/, ""))).join(" · ") ||
          "None"}
      </p>
      <p>Cash after rounds · {game.cash?.join(" → ") || "—"}</p>
      {trace.error ||
        (event?.id === game.event && (
          <ol className="scroll">
            {event.payload.actions.map(([action, ...args], i) => (
              <li key={i}>
                {action} {args.map((v) => JSON.stringify(v)).join(" ")}
              </li>
            ))}
          </ol>
        ))}
    </div>
  );
}
function Detail({ job, live }) {
  const [event, set] = useState(null);
  const active = live.state?.experiment?.job === job;
  const { data: d, error } = useQuery(
    "experiments/" + job,
    live.revision,
    active ? 15000 : 0,
  );
  if (!d) return <p role="status">{error || "Loading experiment…"}</p>;
  return (
    <Panel
      title={"Experiment #" + job}
      icon={GitCompare}
      extra={
        <Badge tone={d.status === "failed" ? "bad" : "violet"}>
          {title(d.decision || d.status)}
        </Badge>
      }
    >
      {error && <p role="alert">{error}</p>}
      <p>
        {config(d.spec)} · {objective(d.spec.objective)} · {d.cohort}
      </p>
      <h3>{d.hypothesis || d.direction?.question || title(d.spec.kind)}</h3>
      {d.direction && <p>{d.direction.rationale}</p>}
      {d.error && <p role="alert">{d.error}</p>}
      {d.review_error && <small>Model review unavailable. The measured results are preserved.</small>}
      {d.gates?.gate_plan && <section className="decision-log">
        <div className="row"><strong>Development decision</strong><b>{d.decision || "Evaluating"}</b></div>
        <small>Parent {d.parent_model ? "#" + d.parent_model : "reference"} · Pair {d.gates.gate_plan.pair.slice(0,12)}</small>
        {["feasibility","comparison","confirmation","transfer"].map(name => {
          const gate = d.gates["gate_"+name];
          return <div key={name} className="row">
            <span>{title(name)}</span>
            <small>{!gate ? "—" : gate.passed ? "Passed" : "Withheld"}
            {gate?.candidate?.n ? " · " + gate.candidate.n + " pairs" : ""}
            {gate?.configurations ? " · " + gate.configurations + " cells" : ""}</small>
          </div>;
        })}
        {d.gates.gate_confirmation && <details><summary>Independent confirmation</summary>
          <Comparison result={d.gates.gate_confirmation}/>
          <small>Adjusted p · {fmt(d.gates.gate_confirmation.adjusted_p,6)}</small>
        </details>}
        {d.gates.confirmation_forecast && <small>Projected confirmation cost · {fmt(d.gates.confirmation_forecast.arm_seconds / 60, 1)} player minutes</small>}
        {d.gates.gate_transfer && <Transfer data={d.gates.gate_transfer} objective={d.spec.objective} />}
        {d.gates.rollback && <p role="alert">Rolled back · {d.gates.rollback.reason}</p>}
      </section>}
      {d.gates?.canary && <p>Post-promotion check · {d.gates.canary.reason}</p>}
      {d.study && <Study data={{...d.study, spec:d.spec, direction:d.direction, decision:d.decision}} />}
      {d.study?.study_result?.candidate?.n && (
        <Comparison result={d.study.study_result} />
      )}
      {d.results && <Comparison result={d.results} />}
      {d.finding && (
        <details>
          <summary>Qwen’s review</summary>
          <p>{d.finding.conclusion}</p>
          <p>{d.finding.next_hypothesis}</p>
        </details>
      )}
      {!d.study && (
        <details>
          <summary>Policy, lineage and protocol</summary>
          <Facts
            items={{
              Baseline: ["agent","planning"].includes(d.protocol.baseline_kind) ? "Sandbox · " + d.protocol.baseline_kind : model(d.protocol.base_model),
              Candidate: model(d.protocol.model),
              Architecture: d.model?.architecture || d.proposal?.architecture,
              "Parent experiment": d.parent_model ? (
                <Link job={d.parent_model} />
              ) : null,
              "Source revision": d.source?.revision?.slice(0, 12),
              Protocol: d.protocol.version,
              "Replicated from": d.protocol.replication ? (
                <Link job={d.protocol.replication} />
              ) : null,
            }}
          />
          {["baseline", "candidate"].map((k) => (
            <div key={k}>
              <strong>{title(k)}</strong>
              {k === "baseline" && ["agent", "planning"].includes(d.protocol.baseline_kind) ? (
                <p>Sandboxed {d.protocol.baseline_kind} · {d.protocol.parent_id?.slice(0, 12)}</p>
              ) : (
                <pre>{JSON.stringify(d.protocol[k], null, 2)}</pre>
              )}
            </div>
          ))}
        </details>
      )}
      <details>
        <summary>Runtime and training · {fmt(d.seconds)} s</summary>
        <Facts
          items={{
            Attempts: d.attempt,
            "CPU seconds": fmt(d.usage?.cpu_seconds),
            "Peak device memory": d.usage?.peak_device_mib ? fmt(d.usage.peak_device_mib)+" MiB" : null,
            "GPU utilization": d.usage?.device_utilization_pct != null ? pct(d.usage.device_utilization_pct/100) : null,
            "Validation accuracy": d.checkpoint?.validation_accuracy != null ? pct(d.checkpoint.validation_accuracy) : null,
            "Peak RSS": d.usage?.peak_sampled_rss
              ? fmt(d.usage.peak_sampled_rss / 2 ** 20) + " MiB"
              : null,
            Examples: d.dataset?.decisions,
            Configurations: d.dataset?.configurations,
          }}
        />
        {d.model?.training && (
          <p>{Object.values(d.model.training).map(title).join(" · ")}</p>
        )}
        {d.training.map((c) => (
          <p key={c.epoch}>
            Epoch {c.epoch} · {c.device} · Policy {fmt(c.policy, 4)} · Value{" "}
            {fmt(c.value, 4)} · {c.sha256.slice(0, 12)}
          </p>
        ))}
      </details>
      {d.games?.length > 0 && (
        <details>
          <summary>Games and action traces · {d.games.length}</summary>
          <select
            aria-label="Recorded game"
            value={event || ""}
            onChange={(e) => set(Number(e.target.value))}
          >
            <option value="">Select a game</option>
            {d.games.map((g) => (
              <option value={g.event} key={g.event}>
                {g.seed} · {g.side} · Ante {g.ante}
              </option>
            ))}
          </select>
          {event && (
            <Trace job={job} game={d.games.find((g) => g.event === event)} />
          )}
        </details>
      )}
    </Panel>
  );
}
export default function Experiments({ live, id, filter }) {
  const [filters, set] = useState(
    filter === "failed" ? { status: "failed" } : {},
  );
  const [desktop, resize] = useState(innerWidth > 940);
  useEffect(() => {
    const update = () => resize(innerWidth > 940);
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  const page = usePage(
    "experiments",
    { ...filters, compact: true, limit: 16 },
    live.revision,
  );
  const selected = id || (desktop ? page.items[0]?.id : null);
  return (
    <div className={"explorer " + (id ? "opened" : "")}>
      <div className="list">
        <Filters
          values={filters}
          set={(v) => {
            set(v);
            if (id) location.hash = "experiments";
          }}
          options={{
            query: ["Search experiments"],
            ...configFilters,
            status: [
              "All statuses",
              ["done", "running", "failed", "queued", "cancelled", "blocked"],
            ],
            objective: [
              "All objectives",
              [
                ["gold", "Standard"],
                ["endless", "Endless"],
              ],
            ],
            kind: [
              "All methods",
              ["cycle", "benchmark", "train", "prototype", "final"],
            ],
          }}
        />
        {page.items.map((d) => (
          <a
            key={d.id}
            className={"entry " + (selected === d.id ? "selected" : "")}
            href={"#experiments/" + d.id}
          >
            <div className="row">
              <strong>
                #{d.id} · {config(d.spec)}
              </strong>
              <Badge>{d.status}</Badge>
            </div>
            <p>{d.hypothesis || title(d.spec.kind)}</p>
            <small>
              {date(d.created)} · {objective(d.spec.objective)} · {d.cohort}
            </small>
          </a>
        ))}
        <Pager page={page} />
      </div>
      <div className="detail">
        <a className="mobile link" href="#experiments">
          <ArrowLeft />
          All experiments
        </a>
        {selected ? (
          <Detail key={selected} job={selected} live={live} />
        ) : (
          <Panel title="Experiment detail" icon={FlaskConical}>
            Select a recorded experiment.
          </Panel>
        )}
      </div>
    </div>
  );
}
