import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

const decks = "red blue yellow green black magic nebula ghost abandoned checkered zodiac painted anaglyph plasma erratic".split(" ");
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
  const [chat, setChat] = useState("");
  const [question, setQuestion] = useState("");
  const [kind, setKind] = useState("cycle");
  const [objective, setObjective] = useState("gold");
  const [deck, setDeck] = useState("red");
  const [stake, setStake] = useState(8);
  const [games, setGames] = useState(8);
  const [cohort, setCohort] = useState("adaptive");
  const [memoryForm, setMemoryForm] = useState({ title: "", description: "", category: "Open questions", label: "Hypothesis" });

  useEffect(() => {
    let mounted = true;
    let timer;
    const refresh = async () => {
      try {
        const [o, h, e, n, m, d, versions, c, mx] = await Promise.all([
          api("overview"), api("health"), api("experiments?limit=40"),
          api("notes?limit=12"), api("memory?limit=30"), api("digests?limit=5"),
          api("models?limit=20"), api("conversation?limit=12"),
          api(`matrix?cohort=${cohort}&objective=${objective}`),
        ]);
        if (!mounted) return;
        setOverview(o); setHealth(h); setExperiments(e.items); setNotes(n.items);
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
  }, [selected, cohort, objective]);

  async function send(path, body) {
    setBusy(true); setError("");
    try {
      const result = await api(path, body);
      if (result.id && path === "control/jobs") select(result.id);
      if (result.id && path === "control/benchmark") select(result.id);
      if (path === "control/autonomy") {
        setOverview((current) => ({ ...current, schedule: body.enabled ? body.spec : null }));
      }
      return result;
    } catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }

  const spec = (task = kind, delay = 0) => ({
    kind: task, objective, deck, stake: Number(stake), games: Number(games),
    workers: 3, epochs: 5, lr: 0.003, device: "auto", priority: 1,
    delay, retries: 1, timeout: 1800,
  });
  const schedule = overview?.schedule;

  async function ask(event) {
    event.preventDefault();
    if (!question.trim()) return;
    const prompt = question.trim(); setQuestion(""); setBusy(true); setError("");
    try { await api("conversation", { question: prompt }); setChats(await api("conversation?limit=12").then((r) => r.items)); }
    catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }

  return <main>
    <header>
      <div><p className="eyebrow">LOCAL RESEARCH LAB</p><h1>Balatro Lab</h1><p>Research console · private access through your Pangolin route</p></div>
      <div className="status"><b>{health?.worker ? "Worker online" : "Worker offline"}</b><span>{health?.ollama?.available ? "Qwen available" : "Qwen unavailable"}</span><span>{schedule ? `Cycles every ${schedule.delay}s idle` : "Autonomy paused"}</span></div>
    </header>
    {error && <div className="error" role="alert">{error}</div>}
    <section className="metrics">
      <Metric label="CPU" value={health?.cpu} suffix="%" />
      <Metric label="Memory" value={health?.ram} suffix="%" />
      <Metric label="GPU" value={health?.gpu} suffix="%" />
      <Metric label="VRAM" value={health?.used == null ? null : health.used / 1024} suffix={` / ${health?.total == null ? "—" : fmt(health.total / 1024)} GB`} />
    </section>
    <section>
      <div className="section-title"><div><p className="eyebrow">CONTROL ROOM</p><h2>Queue research</h2></div><span>{overview?.counts && Object.entries(overview.counts).map(([k, v]) => `${k}: ${v}`).join(" · ")}</span></div>
      <div className="controls">
        <label>Task<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="cycle">Research cycle</option><option value="train">Training run</option><option value="benchmark">Baseline benchmark</option></select></label>
        <label>Objective<select value={objective} onChange={(e) => setObjective(e.target.value)}><option value="gold">Gold Stake win rate</option><option value="endless">Endless ante</option></select></label>
        <label>Deck<select value={deck} onChange={(e) => setDeck(e.target.value)}>{decks.map((x) => <option key={x}>{x}</option>)}</select></label>
        <label>Stake<select value={stake} onChange={(e) => setStake(Number(e.target.value))}>{stakes.map((x, i) => <option value={i + 1} key={x}>{x}</option>)}</select></label>
        <label>Paired games<input type="number" min="2" max="128" value={games} onChange={(e) => setGames(Math.min(128, Math.max(2, Number(e.target.value) || 2)))} /></label>
        <button disabled={busy} onClick={() => send("control/jobs", spec())}>Queue experiment</button>
        <button className="secondary" disabled={busy} onClick={() => send("control/autonomy", schedule ? { enabled: false } : { enabled: true, spec: spec("cycle", 60) })}>{schedule ? "Pause cycles" : "Start cycles"}</button>
      </div>
    </section>
    <section>
      <div className="section-title"><div><p className="eyebrow">EXPERIMENTS</p><h2>Recent work</h2></div><span>{overview?.latest ? `Latest ${overview.latest.deck} · ${stakes[overview.latest.stake - 1]} · ${overview.latest.n} paired games` : "No measured results yet"}</span></div>
      <div className="columns">
        <div className="list">{experiments.map((item) => <button className={`experiment ${selected === item.id ? "selected" : ""}`} key={item.id} onClick={() => select(item.id)}>
          <div className="row"><b>#{item.id} · {item.spec.kind}</b><span className={`pill ${item.status}`}>{item.status}</span></div>
          <span>{item.spec.deck} · {stakes[item.spec.stake - 1]} · {item.spec.objective}</span>
          <small>{item.hypothesis || item.latest.stage} · {item.cohort}</small>
        </button>)}</div>
        <div className="detail">
          {detail ? <>
            <div className="row"><h3>Experiment #{detail.id}</h3>{["queued", "running"].includes(detail.status) && <button className="danger" disabled={busy} onClick={() => send(`control/jobs/${detail.id}/stop`, {})}>Stop job</button>}</div>
            <p>{detail.spec.deck} deck · {stakes[detail.spec.stake - 1]} Stake · {detail.spec.objective} · {detail.cohort}</p>
            <p className="muted">{detail.hypothesis || "No hypothesis recorded"}</p>
            {detail.results && <div className="result-grid">
              <Data label="Candidate wins" value={`${detail.results.candidate.wins} / ${detail.results.candidate.n}`} />
              <Data label="Win rate" value={pct(detail.results.candidate.win_rate)} />
              <Data label="95% interval" value={detail.results.candidate.ci95.map(pct).join(" – ")} />
              <Data label="Mean ante" value={fmt(detail.results.candidate.mean_ante)} />
              <Data label="Paired result" value={`${detail.results.better} better · ${detail.results.worse} worse`} />
              <Data label="Decision" value={detail.decision || "inconclusive"} />
            </div>}
            {detail.finding?.conclusion && <p>{detail.finding.conclusion}</p>}
            <h4>Recorded events</h4><div className="events">{events.map((event) => <details key={event.id}><summary>{event.kind} · {when(event.created)}</summary><pre>{JSON.stringify(event.payload, null, 2)}</pre></details>)}</div>
          </> : <p>Select an experiment or queue a new one.</p>}
        </div>
      </div>
      <div className="subsection"><div className="row"><h3>Model versions</h3><span>Models are evaluated on matching objectives.</span></div>{models.length ? <div className="model-list">{models.map((model) => <article className="model" key={model.job}><div><b>#{model.job} · {model.objective}</b><small>{model.device} · epoch {model.epoch} · {model.sha256?.slice(0, 12)}</small></div><button className="secondary" disabled={busy} onClick={() => send("control/benchmark", { spec: { ...spec("benchmark"), model: model.job } })}>Evaluate</button></article>)}</div> : <p className="muted">No model versions recorded.</p>}</div>
    </section>
    <section>
      <div className="section-title"><div><p className="eyebrow">BENCHMARKS</p><h2>Coverage matrix</h2></div><label>Study<select value={cohort} onChange={(e) => setCohort(e.target.value)}>{["adaptive", "development", "heldout", "qualification"].map((x) => <option key={x}>{x}</option>)}</select></label></div>
      <p className="muted">Measured cells show the latest result for one deck, stake, and objective. Missing cells are unmeasured.</p>
      <div className="matrix">{matrix?.cells.filter((cell) => cell.sample).map((cell) => <div key={`${cell.deck}-${cell.stake}`}><b>{cell.deck} · {stakes[cell.stake - 1]}</b><span>{pct(cell.sample.win_rate)} · {cell.sample.wins}/{cell.sample.n} wins</span></div>)}{matrix?.measured === 0 && <p>No measurements in this study group.</p>}</div>
      <p className="muted">{matrix?.measured ?? 0} of 120 deck/stake combinations measured.</p>
    </section>
    <section>
      <div className="section-title"><div><p className="eyebrow">RESEARCH MEMORY</p><h2>Notebook</h2></div></div>
      <div className="columns">
        <div><h3>Recent cycle notes</h3>{notes.map((note) => <article className="note" key={note.id}><b>#{note.job} · {note.deck} · {stakes[note.stake - 1]}</b><p>{note.hypothesis || note.outcome}</p><small>{note.learned}</small></article>)}</div>
        <div><h3>Append a research note</h3><form className="stack" onSubmit={async (e) => { e.preventDefault(); const result = await send("memory", { ...memoryForm, job: selected || undefined }); if (result) setMemoryForm({ ...memoryForm, title: "", description: "" }); }}>
          <label>Title<input required minLength="2" maxLength="120" value={memoryForm.title} onChange={(e) => setMemoryForm({ ...memoryForm, title: e.target.value })} /></label>
          <label>Category<select value={memoryForm.category} onChange={(e) => setMemoryForm({ ...memoryForm, category: e.target.value })}>{categories.map((x) => <option key={x}>{x}</option>)}</select></label>
          <label>Evidence label<select value={memoryForm.label} onChange={(e) => setMemoryForm({ ...memoryForm, label: e.target.value })}>{["Hypothesis", "Inference", "Rejected claim"].map((x) => <option key={x}>{x}</option>)}</select></label>
          <label>Note<textarea required minLength="3" maxLength="1500" value={memoryForm.description} onChange={(e) => setMemoryForm({ ...memoryForm, description: e.target.value })} /></label>
          <button disabled={busy}>Save note</button>
        </form></div>
      </div>
      <h3>Recent memory</h3><div className="memory-list">{memory.map((item) => <article className="note" key={item.id}><div className="row"><b>{item.title}</b><span className="pill">{item.label}</span></div><p>{item.description}</p><small>{item.category} · {item.author} · {item.job ? `experiment #${item.job}` : "operator note"}</small></article>)}</div>
    </section>
    <section>
      <div className="section-title"><div><p className="eyebrow">LOCAL QWEN</p><h2>Research assistant</h2></div><span>Answers from recorded development results only.</span></div>
      <div className="chat-log">{chats.slice().reverse().map((entry) => <article className="chat" key={entry.id}><b>You</b><p>{entry.question}</p><b>Qwen · unverified explanation</b><p>{entry.answer}</p><small>Sources: {entry.sources.map((x) => `#${x}`).join(", ") || "none"}</small></article>)}</div>
      <form className="chat-form" onSubmit={ask}><label htmlFor="question">Ask about measured research</label><textarea id="question" maxLength="2000" value={question} onChange={(e) => setQuestion(e.target.value)} /><button disabled={busy || !question.trim()}>{busy ? "Working…" : "Ask Qwen"}</button></form>
    </section>
    <section>
      <div className="section-title"><div><p className="eyebrow">REPORTS</p><h2>Research digests</h2></div></div>
      <div className="digest-list">{digests.map((digest) => <details key={digest.id}><summary>{when(digest.created)} · {digest.runs} completed measurements · {digest.failures.length} failures</summary><pre>{JSON.stringify(digest, null, 2)}</pre></details>)}</div>
      <div className="row settings"><span>Automatic digest period · 24 hours</span><button className="secondary" disabled={busy} onClick={() => send("digests/settings", { enabled: true, hours: 24 })}>Enable daily digests</button></div>
    </section>
    <footer>Local research records · development results do not establish held-out performance.</footer>
  </main>;
}

function Metric({ label, value, suffix }) { return <div className="metric"><span>{label}</span><b>{value == null ? "—" : `${fmt(value)}${suffix}`}</b></div>; }
function Data({ label, value }) { return <div className="data"><span>{label}</span><b>{value}</b></div>; }

createRoot(document.getElementById("root")).render(<App />);
