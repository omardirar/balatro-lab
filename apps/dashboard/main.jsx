import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

const decks = "red blue yellow green black magic nebula ghost abandoned checkered zodiac painted anaglyph plasma erratic".split(" ");
const tabs = ["Overview", "Scientist", "Experiments", "Mastery", "Memory"];
const stakes = "White Red Green Black Blue Purple Orange Gold".split(" ");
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
const api = async (path, body) => {
  const response = await fetch("/api/lab/" + path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-lab-action": "confirm" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw Error(data.detail || `Request failed (${response.status})`);
  return data;
};
const fmt = (value) => value == null ? "—" : Number(value).toLocaleString("en-GB", { maximumFractionDigits: 2 });
const pct = (value) => value == null ? "—" : `${(100 * value).toFixed(1)}%`;
const when = (value) => value ? new Date(value * 1000).toLocaleString() : "—";

function App() {
  const [overview, setOverview] = useState(null);
  const [health, setHealth] = useState(null);
  const [experiments, setExperiments] = useState([]);
  const [notes, setNotes] = useState([]);
  const [memory, setMemory] = useState([]);
  const [digests, setDigests] = useState([]);
  const [models, setModels] = useState([]);
  const [detail, setDetail] = useState(null);
  const [events, setEvents] = useState([]);
  const [matrix, setMatrix] = useState(null);
  const [chats, setChats] = useState([]);
  const [selected, select] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState("");
  const [tab, setTab] = useState(() => tabs.find((name) => location.hash === `#${name.toLowerCase()}`) || "Overview");
  const [objective, setObjective] = useState("gold");
  const [experimentQuery, setExperimentQuery] = useState("");
  const [experimentDeck, setExperimentDeck] = useState("");
  const [experimentStatus, setExperimentStatus] = useState("");
  const [memoryQuery, setMemoryQuery] = useState("");
  const [memoryCategory, setMemoryCategory] = useState("");
  const [memoryLabel, setMemoryLabel] = useState("");
  const [memoryDeck, setMemoryDeck] = useState("");
  const [experimentOffset, setExperimentOffset] = useState(null);
  const [experimentNext, setExperimentNext] = useState(null);
  const [activity, setActivity] = useState([]);
  const [cellKey, setCellKey] = useState("");
  const [corrects, setCorrects] = useState(null);
  const [cohort, setCohort] = useState("adaptive");
  const [memoryForm, setMemoryForm] = useState({ title: "", description: "", category: "Open questions", label: "Hypothesis" });

  useEffect(() => {
    const change = () => {
      setTab(tabs.find((name) => location.hash === `#${name.toLowerCase()}`) || "Overview");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  useEffect(() => {
    let mounted = true;
    let timer;
    const refresh = async () => {
      try {
        const [o, h, e, n, m, d, versions, c, mx, timeline] = await Promise.all([
          api("overview"), api("health"),
          api("experiments?" + new URLSearchParams({
            limit: 25, query: experimentQuery,
            ...(experimentDeck && { deck: experimentDeck }),
            ...(experimentStatus && { status: experimentStatus }),
            ...(experimentOffset && { before: experimentOffset }),
          })),
          api("notes?limit=12"), api("memory?" + new URLSearchParams({
            limit: 50, q: memoryQuery, ...(memoryCategory && { category: memoryCategory }),
            ...(memoryLabel && { label: memoryLabel }), ...(memoryDeck && { deck: memoryDeck }),
          })), api("digests?limit=14"),
          api("models?limit=20"), api("conversation?limit=12"),
          api(`matrix?cohort=${cohort}&objective=${objective}`), api("activity?limit=24"),
        ]);
        if (!mounted) return;
        setOverview(o); setHealth(h); setExperiments(e.items); setNotes(n.items);
        setExperimentNext(e.before); setActivity(timeline.items);
        setMemory(m.items); setDigests(d.items); setModels(versions.items);
        setChats(c.items); setMatrix(mx); setError("");
        const activeId = selected ?? e.items[0]?.id ?? null;
        if (selected == null && activeId) select(activeId);
        if (activeId) {
          const [record, log] = await Promise.all([
            api(`experiments/${activeId}`), api(`experiments/${activeId}/events?limit=80`),
          ]);
          if (mounted) { setDetail(record); setEvents(log.items); }
        } else if (mounted) { setDetail(null); setEvents([]); }
      } catch (err) {
        if (mounted) setError(String(err));
      } finally {
        if (mounted) timer = setTimeout(refresh, 7000);
      }
    };
    refresh();
    return () => { mounted = false; clearTimeout(timer); };
  }, [selected, cohort, objective, experimentQuery, experimentDeck, experimentStatus, experimentOffset, memoryQuery, memoryCategory, memoryLabel, memoryDeck]);

  async function send(path, body) {
    setBusy(true); setError("");
    try {
      const result = await api(path, body);
      if (path === "control/research") {
        setOverview((current) => ({ ...current, research: result }));
      }
      return result;
    } catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }

  const research = overview?.research;
  const active = research?.plan;
  const latest = research?.latest_finding;
  const activeJob = overview?.active?.find((job) => job.id === research?.job);
  const cell = matrix?.cells.find((item) => `${item.deck}-${item.stake}` === cellKey);
  const openExperiment = (id) => { select(id); location.hash = "experiments"; };
  const controls = [
    ["start", "START RESEARCH", research?.mode === "stopped"],
    ["pause", "PAUSE RESEARCH", research?.mode === "running"],
    ["resume", "RESUME RESEARCH", research?.mode === "paused"],
    ["stop", "STOP RESEARCH", ["running", "paused"].includes(research?.mode)],
  ];

  async function ask(event) {
    event.preventDefault();
    if (!question.trim()) return;
    const prompt = question.trim(); setQuestion(""); setBusy(true); setError("");
    try { await api("conversation", { question: prompt }); setChats(await api("conversation?limit=12").then((r) => r.items)); }
    catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }

  return <div className="shell">
    <aside className="sidebar"><a className="brand" href="#overview">Balatro Lab</a>
      <nav aria-label="Research sections">{tabs.map((name) => <a href={`#${name.toLowerCase()}`} aria-current={tab === name ? "page" : undefined} key={name}>{name}</a>)}</nav>
    </aside>
    <main>
    <header>
      <div><h1>{tab}</h1></div>
      <div className="status"><b>{health?.worker ? "Worker online" : "Worker offline"}</b><span>{health?.ollama?.available ? "Qwen available" : "Qwen unavailable"}</span><span role="status">{research?.phase || "Connecting"}</span></div>
    </header>
    {error && <div className="error" role="alert">{error}</div>}
    {(tab === "Overview" || tab === "Scientist") && <section>
      <div className="section-title"><h2>Research session</h2><span>{active && `${active.deck} · ${stakes[active.stake - 1]} · ${active.objective === "gold" ? "Standard" : "Endless"}`}</span></div>
      <div className="actions">{controls.filter(([, , visible]) => visible).map(([action, label]) =>
        <button key={action} className={action === "stop" ? "secondary" : ""} disabled={busy} onClick={() => send("control/research", { action })}>{label}</button>
      )}</div>
      {research?.error && <p role="alert">{research.error}</p>}
      {research?.mode === "paused" && research?.job_status === "running" && <p className="muted">The active experiment is finishing.</p>}
      {active ? <div className="study">
        <h3>{active.direction}</h3>
        <p>{active.question}</p>
        <p className="muted">{active.rationale}</p>
        {research.proposal && <p><strong>Hypothesis</strong> {research.proposal.hypothesis}</p>}
        {activeJob?.latest?.progress != null && <label>Experiment progress <progress max="1" value={activeJob.latest.progress} /></label>}
        {research.job && <button className="secondary" onClick={() => openExperiment(research.job)}>Experiment #{research.job} · {research.job_status}</button>}
      </div> : <p className="muted">Start research to let Qwen review coverage and choose an experiment.</p>}
      {latest && <div className="subsection">
        <h3>Latest reviewed experiment</h3>
        <p>{latest.results.candidate.n} paired games · {latest.results.better} better · {latest.results.worse} worse · {latest.retained ? "retained" : latest.results.regression ? "regression" : "inconclusive"}</p>
        <p><strong>Qwen’s interpretation</strong> {latest.conclusion}</p>
        <p><strong>Next investigation</strong> {latest.next_hypothesis}</p>
      </div>}
    </section>}
    {tab === "Overview" && <>
      <section className="metrics" aria-label="Hardware telemetry">
        <Metric label="CPU" value={health?.cpu} suffix="%" />
        <Metric label="RAM" value={health?.ram} suffix="%" />
        <Metric label="GPU" value={health?.gpu} suffix="%" />
        <Metric label="VRAM" value={health?.used == null ? null : health.used / 1024} suffix={` / ${health?.total == null ? "—" : fmt(health.total / 1024)} GB`} />
      </section>
      <section>
        <h2>Development evidence</h2>
        <p className="muted">Shared incumbent · Standard {overview?.universal_incumbents?.gold?.job ? `#${overview.universal_incumbents.gold.job}` : "heuristic"} · Endless {overview?.universal_incumbents?.endless?.job ? `#${overview.universal_incumbents.endless.job}` : "heuristic"}</p>
        <p className="muted">{overview?.regressions ?? "—"} recorded regressions · {overview?.counts?.failed ?? 0} failed jobs</p>
        <div className="columns">
          <div><h3>Lowest measured win rates</h3>{overview?.weakest.map((row) => <p key={row.job}>{row.deck} · {stakes[row.stake - 1]} · {pct(row.win_rate)} ({row.wins}/{row.n})</p>)}</div>
          <div><h3>Recent measurements</h3>{overview?.recent.slice(0, 5).map((row) => <p key={row.job}><button className="link" onClick={() => openExperiment(row.job)}>#{row.job} · {row.deck} {stakes[row.stake - 1]}</button> {row.objective === "endless" ? `Ante ${fmt(row.mean_ante)}` : pct(row.win_rate)}</p>)}</div>
        </div>
      </section>
    </>}
    {tab === "Experiments" && <section>
      <div className="section-title"><h2>Experiment history</h2></div>
      <div className="filters">
        <label>Search experiments<input value={experimentQuery} onChange={(e) => { setExperimentOffset(null); setExperimentQuery(e.target.value); }} maxLength="120" /></label>
        <label>Deck<select value={experimentDeck} onChange={(e) => { setExperimentOffset(null); setExperimentDeck(e.target.value); }}><option value="">All decks</option>{decks.map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>Status<select value={experimentStatus} onChange={(e) => { setExperimentOffset(null); setExperimentStatus(e.target.value); }}><option value="">All statuses</option>{["done", "failed", "running", "cancelled", "queued", "blocked"].map((name) => <option key={name}>{name}</option>)}</select></label>
      </div>
      <div className="columns">
        <div className="list">{experiments.map((item) => <button className={`experiment ${selected === item.id ? "selected" : ""}`} key={item.id} onClick={() => select(item.id)}>
          <div className="row"><b>#{item.id} · {item.spec.kind}</b><span className={`pill ${item.status}`}>{item.status}</span></div>
          <span>{item.spec.deck} · {stakes[item.spec.stake - 1]} · {item.spec.objective}</span>
          <small>{item.hypothesis || item.latest.stage} · {item.cohort}</small>
        </button>)}</div>
        <div className="detail">
          {detail ? <>
            <h3>Experiment #{detail.id}</h3>
            <p>{detail.spec.deck} deck · {stakes[detail.spec.stake - 1]} Stake · {detail.spec.objective} · {detail.cohort}</p>
            <p className="muted">{detail.hypothesis || "No hypothesis recorded"}</p>
            {detail.results && <div className="result-grid">
              <Data label="Candidate wins" value={`${detail.results.candidate.wins} / ${detail.results.candidate.n}`} />
              <Data label="Runtime" value={detail.seconds == null ? "—" : `${fmt(detail.seconds)} s`} />
              <Data label="Baseline model" value={detail.protocol.base_model ?? "Heuristic"} />
              <Data label="Candidate model" value={detail.protocol.model ?? "Heuristic"} />
              <Data label="Win rate" value={pct(detail.results.candidate.win_rate)} />
              <Data label="95% interval" value={detail.results.candidate.ci95.map(pct).join(" – ")} />
              <Data label="Mean ante" value={fmt(detail.results.candidate.mean_ante)} />
              <Data label="Paired result" value={`${detail.results.better} better · ${detail.results.worse} worse`} />
              <Data label="Decision" value={detail.decision || "inconclusive"} />
            </div>}
            {detail.finding?.conclusion && <p>{detail.finding.conclusion}</p>}
            <h4>Recorded events</h4><div className="events">{events.map((event) => <details key={event.id}><summary>{event.kind} · {when(event.created)}</summary><pre>{JSON.stringify(event.payload, null, 2)}</pre></details>)}</div>
          </> : <p>Select an experiment to inspect its evidence.</p>}
        </div>
      </div>
      <div className="actions">{experimentOffset && <button className="secondary" onClick={() => setExperimentOffset(null)}>Latest page</button>}{experimentNext && <button className="secondary" onClick={() => setExperimentOffset(experimentNext)}>Older experiments</button>}</div>
      <details className="subsection"><summary>Model versions</summary>{models.map((model) => <p key={model.job}>#{model.job} · {model.objective} · {model.device} · epoch {model.epoch} · {model.sha256?.slice(0, 12)}</p>)}</details>
    </section>}
    {tab === "Mastery" && <section>
      <div className="section-title"><h2>Deck and stake coverage</h2></div>
      <div className="filters">
        <label>Study<select value={cohort} onChange={(e) => setCohort(e.target.value)}>{["adaptive", "development", "heldout", "qualification"].map((x) => <option key={x}>{x}</option>)}</select></label>
        <label>Objective<select value={objective} onChange={(e) => setObjective(e.target.value)}><option value="gold">Standard win rate</option><option value="endless">Endless survival</option></select></label>
      </div>
      <p className="muted">{matrix?.measured ?? 0} of 120 combinations measured. A dash marks an unmeasured cell.</p>
      <div className="coverage" aria-label="All 120 deck and stake combinations">{decks.map((deck) => <div className="coverage-row" key={deck}>
        <h3>{deck}</h3>
        <div>{stakes.map((stake, index) => {
          const key = `${deck}-${index + 1}`;
          const sample = matrix?.cells.find((item) => item.deck === deck && item.stake === index + 1)?.sample;
          return <button key={key} aria-pressed={key === cellKey} className={sample?.regression ? "cell regression" : "cell"} onClick={() => setCellKey(key)}>
            <span>{stake}</span><b>{sample ? objective === "endless" ? fmt(sample.mean_ante) : pct(sample.win_rate) : "—"}</b>
          </button>;
        })}</div>
      </div>)}</div>
      {cell && <div className="subsection" aria-live="polite">
        <h3>{cell.deck} · {stakes[cell.stake - 1]} Stake</h3>
        {cell.sample ? <>
          <p>{cell.sample.n} paired seeds · model {cell.sample.model ?? "heuristic"} · {when(cell.sample.at)}</p>
          <p>Win interval {cell.sample.ci95.map(pct).join("–")} · Mean ante {fmt(cell.sample.mean_ante)} · {cell.sample.direction}</p>
          <p>Mean score {fmt(cell.sample.mean_score)} · Peak hand {fmt(cell.sample.peak)}</p>
          {cell.sample.n < 32 && <p className="muted">Small development sample.</p>}
          <p className="muted">Development measurements are specific to each recorded candidate and seed protocol.</p>
          <details><summary>Recent measurements</summary>{cell.trend.map((row) => <p key={row.job}>{when(row.at)} · {objective === "endless" ? fmt(row.mean_ante) : pct(row.win_rate)} · {row.n} seeds</p>)}</details>
          <button className="secondary" onClick={() => openExperiment(cell.sample.job)}>Open experiment #{cell.sample.job}</button>
        </> : <p>Insufficient evidence. No completed evaluation in this study.</p>}
      </div>}
      {matrix?.measured > 0 && <details className="subsection">
        <summary>Compare measured decks and stakes</summary>
        <div className="columns">
          <div><h3>Decks</h3>{decks.map((deck) => <CoverageMetric key={deck} label={deck} samples={matrix.cells.filter((cell) => cell.deck === deck && cell.sample)} objective={objective} />)}</div>
          <div><h3>Stakes</h3>{stakes.map((stake, i) => <CoverageMetric key={stake} label={stake} samples={matrix.cells.filter((cell) => cell.stake === i + 1 && cell.sample)} objective={objective} />)}</div>
        </div>
        <p className="muted">Each mean weights measured cells equally. Cells can have different candidate versions.</p>
      </details>}
    </section>}
    {tab === "Memory" && <section>
      <div className="section-title"><h2>Research notebook</h2></div>
      <div className="filters">
        <label>Search memory<input value={memoryQuery} maxLength="120" onChange={(e) => setMemoryQuery(e.target.value)} /></label>
        <label>Category<select value={memoryCategory} onChange={(e) => setMemoryCategory(e.target.value)}><option value="">All categories</option>{categories.map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>Evidence<select value={memoryLabel} onChange={(e) => setMemoryLabel(e.target.value)}><option value="">All labels</option>{["Verified fact", "Supported finding", "Hypothesis", "Inference", "Rejected claim"].map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>Deck<select value={memoryDeck} onChange={(e) => setMemoryDeck(e.target.value)}><option value="">All decks</option>{decks.map((name) => <option key={name}>{name}</option>)}</select></label>
      </div>
      <div className="columns">
        <div><h3>Recent cycle notes</h3>{notes.map((note) => <article className="note" key={note.id}><b>#{note.job} · {note.deck} · {stakes[note.stake - 1]}</b><p>{note.hypothesis || note.outcome}</p><small>{note.learned}</small></article>)}</div>
        <div><h3>Append a research note</h3><form className="stack" onSubmit={async (e) => { e.preventDefault(); const result = await send("memory", { ...memoryForm, corrects: corrects || undefined }); if (result) { setCorrects(null); setMemoryForm({ ...memoryForm, title: "", description: "" }); } }}>
          <label>Title<input required minLength="2" maxLength="120" value={memoryForm.title} onChange={(e) => setMemoryForm({ ...memoryForm, title: e.target.value })} /></label>
          <label>Category<select value={memoryForm.category} onChange={(e) => setMemoryForm({ ...memoryForm, category: e.target.value })}>{categories.map((x) => <option key={x}>{x}</option>)}</select></label>
          <label>Evidence label<select value={memoryForm.label} onChange={(e) => setMemoryForm({ ...memoryForm, label: e.target.value })}>{["Hypothesis", "Inference", "Rejected claim"].map((x) => <option key={x}>{x}</option>)}</select></label>
          <label>Note<textarea required minLength="3" maxLength="1500" value={memoryForm.description} onChange={(e) => setMemoryForm({ ...memoryForm, description: e.target.value })} /></label>
          {corrects && <p>Correction to note #{corrects} <button type="button" className="secondary" onClick={() => setCorrects(null)}>Clear</button></p>}<button disabled={busy}>Save note</button>
        </form></div>
      </div>
      <h3>Recent memory</h3><div className="memory-list">{memory.map((item) => <article className="note" key={item.id}><div className="row"><b>{item.title}</b><span className="pill">{item.label}</span></div><p>{item.description}</p><small>{item.category} · {item.author} · {item.confidence}</small>
        {item.job && <button className="link" onClick={() => openExperiment(item.job)}>Experiment #{item.job}</button>}
        {item.corrects && <small>Corrects note #{item.corrects}</small>}
        <button className="link" onClick={() => { setCorrects(item.id); document.querySelector("form.stack input")?.focus(); }}>Add correction</button>
      </article>)}</div>
    </section>}
    {tab === "Scientist" && <>
    <section><h2>Research activity</h2><ol className="timeline">{activity.map((event) => <li key={event.id}><time>{when(event.created)}</time> {event.kind.replaceAll("_", " ")} {event.job && <button className="link" onClick={() => openExperiment(event.job)}>#{event.job}</button>}</li>)}</ol></section>
    <section>
      <div className="section-title"><div><p className="eyebrow">LOCAL QWEN</p><h2>Research assistant</h2></div><span>Answers from recorded development results only.</span></div>
      <div className="chat-log">{chats.slice().reverse().map((entry) => <article className="chat" key={entry.id}><b>You</b><p>{entry.question}</p><b>Qwen · unverified explanation</b><p>{entry.answer}</p><small>Sources: {entry.sources.map((x) => `#${x}`).join(", ") || "none"}</small></article>)}</div>
      <form className="chat-form" onSubmit={ask}><label htmlFor="question">Ask about measured research</label><textarea id="question" maxLength="2000" value={question} onChange={(e) => setQuestion(e.target.value)} /><button disabled={busy || !question.trim()}>{busy ? "Working…" : "Ask Qwen"}</button></form>
    </section></>}
    {(tab === "Overview" || tab === "Memory") && <section>
      <div className="section-title"><div><p className="eyebrow">REPORTS</p><h2>Research digests</h2></div></div>
      <div className="digest-list">{digests.map((digest) => <details key={digest.id}>
        <summary>{when(digest.created)} · {digest.runs} measurements · {digest.failures.length} failures</summary>
        <div className="digest-content">
          <h3>Measured results</h3>
          {digest.changes.slice(0, 10).map((row) => <p key={row.job}><button className="link" onClick={() => openExperiment(row.job)}>#{row.job} {row.deck} · {stakes[row.stake - 1]}</button> {row.objective === "endless" ? `Mean ante ${fmt(row.mean_ante)}` : `${row.wins}/${row.n} wins`} · {row.direction}</p>)}
          {digest.failures.length > 0 && <p>Failed experiments {digest.failures.map((id) => `#${id}`).join(", ")}</p>}
          <p>{digest.memory} notebook entries · {digest.counts?.model ?? 0} model versions</p>
          {digest.research?.direction && <p>Research direction · {digest.research.direction.direction}</p>}
          {digest.next && <><h3>Qwen’s next question</h3><p>{digest.next.text}</p></>}
        </div>
      </details>)}</div>
    </section>}
    <footer>Local research records · development results do not establish held-out performance.</footer>
  </main></div>;
}

function CoverageMetric({ label, samples, objective }) {
  const field = objective === "endless" ? "mean_ante" : "win_rate";
  const mean = samples.length ? samples.reduce((total, cell) => total + cell.sample[field], 0) / samples.length : null;
  return <div className="coverage-metric"><span>{label}</span>{mean != null && <meter aria-label={`${label} mean`} min="0" max={objective === "endless" ? Math.max(10, mean) : 1} value={mean} />}<b>{mean == null ? "—" : objective === "endless" ? fmt(mean) : pct(mean)}</b><small>{samples.length} cells</small></div>;
}

function Metric({ label, value, suffix }) { return <div className="metric"><span>{label}</span><b>{value == null ? "—" : `${fmt(value)}${suffix}`}</b></div>; }
function Data({ label, value }) { return <div className="data"><span>{label}</span><b>{value}</b></div>; }

createRoot(document.getElementById("root")).render(<App />);

if ("serviceWorker" in navigator && isSecureContext) navigator.serviceWorker.register("/lab/sw.js").catch(console.error);
