import React, { useState } from "react";
import { Play, Pause, Square, Orbit, FlaskConical } from "lucide-react";
import { title, Link, config, objective, Panel, Badge, pct } from "./shared";
export function Controls({ live }) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const state = live.state;
  const mode = state?.mode || "stopped";
  async function act(action) {
    setBusy(true);
    setError("");
    try {
      await live.control(action);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  const action =
    mode === "stopped" ? "start" : mode === "paused" ? "resume" : "pause";
  return (
    <div className="controls">
      <button
        className="primary"
        disabled={!live.connected || busy}
        onClick={() => act(action)}
      >
        {action === "pause" ? <Pause /> : <Play />}
        {action.toUpperCase()} RESEARCH
      </button>
      {mode !== "stopped" && (
        <button
          className="stop"
          disabled={!live.connected || busy}
          onClick={() => act("stop")}
        >
          <Square />
          STOP RESEARCH
        </button>
      )}
      {error && <span role="alert">{error}</span>}
    </div>
  );
}
export function Direction({ live }) {
  const s = live.state,
    p = s?.plan,
    exp = s?.experiment;
  const active = exp && s.worker && live.connected;
  return (
    <Panel
      icon={Orbit}
      title={
        ["stopped", "paused"].includes(s?.mode) && !exp
          ? "Last research direction"
          : "Research direction"
      }
      className="focus"
      extra={
        <Badge tone={active ? "good" : "violet"}>
          {!live.connected ? "Disconnected" : title(s?.phase)}
        </Badge>
      }
    >
      {s?.error && <p role="alert">{s.error}</p>}
      {s?.phase === "attention" && <strong>Research paused. Resolve the reported issue before resuming.</strong>}
      {s?.retry_at > Date.now()/1000 && <small>Next attempt · {new Date(s.retry_at*1000).toLocaleString("en-GB")}</small>}
      {exp?.pairs != null && <div className="row"><span>{title(exp.measured_stage)} · verified pairs</span><strong>{exp.pairs} / {exp.total}</strong></div>}
      {exp?.at && <small>Last recorded progress · {new Date(exp.at*1000).toLocaleString("en-GB")}</small>}
      {p ? (
        <>
          <div className="tags">
            <span>{config(p)}</span>
            <span>{objective(p.objective)}</span>
            <span>
              {p.games} {p.operation === "prototype" ? "inputs" : "pairs"}
            </span>
          </div>
          <h3>{p.question}</h3>
          <small>Qwen · {title(p.direction)}</small>
          <details open={innerWidth > 650}>
            <summary>Motivation</summary>
            <p>{p.rationale}</p>
          </details>
          {s.proposal && (
            <div className="hypothesis">
              <strong>Hypothesis</strong>
              <p>{s.proposal.hypothesis}</p>
            </div>
          )}
          <div className="run">
            <div className="row">
              <Link job={s.job}>
                <FlaskConical />
                Experiment #{s.job}
              </Link>
              <small>
                {title(p.operation)} · {title(s.job_status)}
              </small>
            </div>
            {s.study_review && (
              <>
                <p>{s.study_review.conclusion}</p>
                <small>Next · {s.study_review.next_hypothesis}</small>
              </>
            )}
            {s.job_status === "failed" && (
              <p role="alert">
                {s.job_error ||
                  "Experiment failed. Open the experiment for diagnostics."}
              </p>
            )}
            {exp && (
              <>
                <div className="row">
                  <span>
                    {!active ? "Last recorded · " : ""}
                    {title(exp.kind)}
                  </span>
                  <b>{exp.progress != null ? pct(exp.progress) : ""}</b>
                </div>
                {exp.progress != null && (
                  <progress value={exp.progress} max="1" />
                )}
              </>
            )}
            {s.mode === "paused" && exp && (
              <small>
                Active work can finish while new decisions are paused.
              </small>
            )}
          </div>
        </>
      ) : (
        <h3>
          {!s
            ? "Waiting for the research ledger…"
            : s.phase === "monitoring" ? "Checking the newly promoted player"
            : s.mode === "running"
              ? "Waiting for Qwen’s first recorded decision."
              : "Start research to let Qwen select the next experiment."}
        </h3>
      )}
    </Panel>
  );
}
