import { Programme } from "./Programme";
import React, { useState } from "react";
import {
  History,
  NotebookText,
  MessageSquare,
  Send,
  ScanSearch,
} from "lucide-react";
import { api, useQuery, usePage } from "./api";
import {
  Panel,
  Link,
  Pager,
  date,
  title,
  fmt,
  ci,
  Badge,
  config,
} from "./shared";
import { Direction } from "./Session";
export function Timeline({ events }) {
  return (
    <Panel icon={History} title="Activity">
      <ol className="timeline">
        {events.map((e) => (
          <li key={e.id}>
            <div className="row">
              <span>
                {title(e.kind)} <Link job={e.job} />
              </span>
              <small>{date(e.created)}</small>
            </div>
            {e.description && <p>{e.description}</p>}
          </li>
        ))}
      </ol>
      {!events.length && <small>Waiting for recorded activity.</small>}
    </Panel>
  );
}
export function Finding({ finding: f }) {
  const c = f?.candidate;
  return (
    <Panel
      title="Latest review"
      icon={ScanSearch}
      extra={<Link job={f?.job} />}
    >
      {f ? (
        <>
          <div className="row">
            <strong>{f.key}</strong>
            <Badge>
              {f.comparison?.regression
                ? "Regression"
                : f.retained
                  ? "Retained"
                  : title(f.verdict) || "Inconclusive"}
            </Badge>
          </div>
          <p>
            {c?.wins} / {c?.n} wins · 95% interval {ci(c)} · Mean ante{" "}
            {fmt(c?.mean_ante)}
          </p>
          <p className="muted">
            {f.comparison?.better} better · {f.comparison?.worse} worse · Sign
            test p = {fmt(f.comparison?.sign_p, 5)}
          </p>
          <strong>Qwen’s interpretation</strong>
          <p>{f.conclusion}</p>
          <strong>Next investigation</strong>
          <p>{f.next_hypothesis}</p>
        </>
      ) : (
        <small>No completed reviews yet.</small>
      )}
    </Panel>
  );
}
function Conversation() {
  const [question, set] = useState(""),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [rev, refresh] = useState(0);
  const chat = useQuery("conversation?limit=16", rev);
  async function ask(e) {
    e.preventDefault();
    wait(true);
    fail("");
    try {
      await api("conversation", { question: question.trim() });
      set("");
      refresh(rev + 1);
    } catch (err) {
      fail(err.message);
    } finally {
      wait(false);
    }
  }
  return (
    <Panel icon={MessageSquare} title="Ask Qwen">
      <small>
        Local conversation · Answers are interpretations of development records.
      </small>
      <form onSubmit={ask}>
        <textarea
          aria-label="Question"
          placeholder="Ask about a result or strategy…"
          maxLength={2000}
          value={question}
          disabled={busy}
          onChange={(e) => set(e.target.value)}
        />
        <button className="primary" disabled={!question.trim() || busy}>
          <Send />
          {busy ? "Waiting for Qwen…" : "Ask Qwen"}
        </button>
      </form>
      {(error || chat.error) && <p role="alert">{error || chat.error}</p>}
      <div className="scroll">
        {chat.data?.items.map((c) => (
          <article key={c.id}>
            <strong>{c.question}</strong>
            <p>{c.answer}</p>
            {c.sources.map((job) => (
              <Link key={job} job={job} />
            ))}
          </article>
        ))}
      </div>
    </Panel>
  );
}
export default function Scientist({ live }) {
  const notes = usePage("notes", { limit: 8 }, live.revision);
  return (
    <div className="workspace">
      <div className="stack">
        <Direction live={live} />
        <Programme live={live} />
        <Finding finding={live.state?.latest_finding} />
        <Panel icon={NotebookText} title="Research notes">
          {notes.items.map((n) => (
            <details key={n.id}>
              <summary>
                #{n.job} · {config(n)} · {date(n.created)}
              </summary>
              <h3>{n.question}</h3>
              <p>{n.motivation}</p>
              <p>{n.hypothesis}</p>
              <strong>Measured outcome</strong>
              <p>{n.outcome}</p>
              <p>{n.learned}</p>
              <p>{n.failed}</p>
              <strong>Interpretation</strong>
              <p>{n.interpretation}</p>
              <p>{n.next}</p>
              <Link job={n.job}>Inspect evidence</Link>
            </details>
          ))}
          <Pager page={notes} />
        </Panel>
      </div>
      <div className="stack">
        <Conversation />
        <Timeline events={live.events} />
      </div>
    </div>
  );
}
