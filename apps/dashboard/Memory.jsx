import React, { useState } from "react";
import { BookOpen, PenLine } from "lucide-react";
import { api, usePage, useQuery } from "./api";
import {
  Panel,
  Link,
  Pager,
  Badge,
  Filters,
  configFilters,
  Filter,
  config,
  date,
} from "./shared";
import Digests from "./Digests";
const categories = [
  "Core game mechanics",
  "Deck-specific knowledge",
  "Stake-specific knowledge",
  "Joker synergies",
  "Strategic discoveries",
  "Economy knowledge",
  "Search discoveries",
  "Failed approaches",
  "Research hypotheses",
  "Open questions",
  "Current research direction",
];
const labels = ["Hypothesis", "Inference", "Rejected claim"];
function History({ id }) {
  const { data, error } = useQuery("memory?thread=" + id + "&limit=100");
  return (
    <>
      {error ||
        data?.items.map((m) => (
          <article key={m.id}>
            <small>
              #{m.id} · {m.author} · {date(m.created)}{" "}
              {m.corrects && "· Revises #" + m.corrects}
            </small>
            <p>{m.description}</p>
          </article>
        ))}
    </>
  );
}
function Annotation({ prior, close, save }) {
  const [form, set] = useState({
    title: "",
    description: "",
    label: "Inference",
    category: prior?.category || "Open questions",
  });
  const [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const change = (k, v) => set({ ...form, [k]: v });
  async function submit(e) {
    e.preventDefault();
    wait(true);
    try {
      await api("memory", {
        ...form,
        corrects: prior?.id,
        contradicts: Number(e.target.elements.contradicts?.value) || undefined,
        job: prior?.job || Number(e.target.elements.source?.value) || undefined,
      });
      save();
    } catch (err) {
      fail(err.message);
      wait(false);
    }
  }
  return (
    <form onSubmit={submit}>
      <h3>{prior ? "Correction to #" + prior.id : "Operator note"}</h3>
      <input
        required
        minLength="2"
        maxLength="120"
        placeholder="Title"
        aria-label="Title"
        value={form.title}
        onChange={(e) => change("title", e.target.value)}
      />
      <textarea
        required
        minLength="3"
        maxLength="1500"
        placeholder="Observation and supporting evidence"
        aria-label="Description"
        value={form.description}
        onChange={(e) => change("description", e.target.value)}
      />
      <Filter
        all={false}
        label="Category"
        value={form.category}
        onChange={(v) => change("category", v)}
        options={categories}
      />
      <Filter
        all={false}
        label="Evidence level"
        value={form.label}
        onChange={(v) => change("label", v)}
        options={labels}
      />
      {prior && (
        <input
          type="number"
          name="contradicts"
          min="1"
          placeholder="Contradicting experiment ID (optional)"
          aria-label="Contradicting experiment ID"
        />
      )}
      {!prior && (
        <input
          type="number"
          min="1"
          name="source"
          placeholder="Development experiment ID (optional)"
          aria-label="Development experiment ID"
        />
      )}
      {error && <p role="alert">{error}</p>}
      <div className="row">
        <button type="button" disabled={busy} onClick={close}>
          Cancel
        </button>
        <button disabled={busy} className="primary">
          Append note
        </button>
      </div>
    </form>
  );
}
export default function Memory({ live }) {
  const [filters, set] = useState({}),
    [editing, edit] = useState(false),
    [revision, refresh] = useState(0),
    [thread, open] = useState(null);
  const page = usePage(
    "memory",
    { limit: 15, ...filters },
    revision + live.revision,
  );
  return (
    <div className="workspace">
      <Panel
        title="Knowledge base"
        icon={BookOpen}
        extra={
          <button onClick={() => edit(null)}>
            <PenLine />
            Add note
          </button>
        }
      >
        {editing !== false && (
          <Annotation
            key={editing?.id || 0}
            prior={editing}
            close={() => edit(false)}
            save={() => {
              edit(false);
              refresh(revision + 1);
              open(null);
            }}
          />
        )}
        <Filters
          values={filters}
          set={set}
          options={{
            q: ["Search memory"],
            category: ["All categories", categories],
            label: [
              "All evidence",
              ["Verified fact", "Supported finding", ...labels],
            ],
            ...configFilters,
          }}
        />
        {page.items.map((m) => (
          <article key={m.id}>
            <div className="row">
              <Badge
                tone={
                  m.author === "operator"
                    ? "operator"
                    : m.label === "Verified fact"
                      ? "good"
                      : m.label === "Rejected claim"
                        ? "bad"
                        : "violet"
                }
              >
                {m.label}
              </Badge>
              <small>
                {m.author} · #{m.id}
              </small>
            </div>
            <h3>{m.title}</h3>
            <small>
              {m.category} {m.deck && " · " + config(m)}{" "}
              {m.corrects && " · Revises #" + m.corrects}
            </small>
            <p>{m.description}</p>
            <small>{m.confidence}</small>
            <div className="row">
              <Link job={m.job}>Experiment #{m.job}</Link>
              <button onClick={() => open(thread === m.id ? null : m.id)}>
                Revisions
              </button>
              <button
                onClick={() => {
                  edit(m);
                  window.scrollTo(0, 0);
                }}
              >
                Correct
              </button>
            </div>
            {m.contradicts && (
              <p>
                Contradicting experiment <Link job={m.contradicts} />
              </p>
            )}
            {thread === m.id && <History id={m.id} />}
          </article>
        ))}
        <Pager page={page} />
      </Panel>
      <div className="stack">
        <Digests />
        <Panel title="Evidence guide">
          <p>
            Verified facts record host measurements. Supported findings reflect
            paired comparisons.
          </p>
          <p>
            Qwen’s hypotheses and interpretations remain provisional. Operator
            corrections append a linked revision.
          </p>
        </Panel>
      </div>
    </div>
  );
}
