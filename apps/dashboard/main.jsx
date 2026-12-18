import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
async function api(path, body) {
  const r = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const data = await r.json();
  if (!r.ok) throw Error(JSON.stringify(data.detail));
  return data;
}
const decks =
  "red blue yellow green black magic nebula ghost abandoned checkered zodiac painted anaglyph plasma erratic".split(
    " ",
  );
const stakes = "White Red Green Black Blue Purple Orange Gold".split(" ");
const fmt = (n) =>
  n?.toLocaleString("en-GB", { maximumFractionDigits: 2 }) ?? "—";
const pct = (n) => fmt(100 * n) + "%";
function Meter({ label, value, text }) {
  return (
    <div className="meter">
      <div className="spread">
        <small>{label}</small>
        <b>{text ?? (value == null ? "—" : value + "%")}</b>
      </div>
      <progress max="100" value={value ?? 0} />
    </div>
  );
}
function Compare({ r }) {
  if (!r) return <p>Paired results will appear after evaluation.</p>;
  return (
    <>
      <div className="spread">
        <h2>Paired results</h2>
        <small>
          {r.split} · {r.baseline.n} seeds
        </small>
      </div>
      <table>
        <thead>
          <tr>
            <th>Metric</th>
            <th>Baseline</th>
            <th>Candidate</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries({
            Wins: (x) => x.wins,
            "Win rate": (x) => pct(x.win_rate),
            "95% interval": (x) => x.ci95.map(pct).join(" – "),
            "Mean ante": (x) => fmt(x.mean_ante),
            "Highest ante": (x) => x.max_ante,
            "Mean score": (x) => fmt(x.mean_score),
            "Best hand": (x) => fmt(x.peak),
          }).map(([name, fn]) => (
            <tr key={name}>
              <td>{name}</td>
              <td>{fn(r.baseline)}</td>
              <td>{fn(r.candidate)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Paired sign test · {r.metric} · p = {Number(r.sign_p.toPrecision(3))} ·{" "}
        {r.better} better / {r.worse} worse
      </p>
    </>
  );
}
function Plot({ events }) {
  let games = events
    .filter((e) => e.kind === "game" && e.payload.side === "candidate")
    .reverse();
  let epochs = events.filter((e) => e.kind === "checkpoint").reverse();
  let best = games.sort((a, b) => b.payload.total - a.payload.total)[0]
    ?.payload;
  return (
    <>
      {[
        [
          "Score by ante · highest scoring run",
          Object.values(best?.scaling ?? {}),
        ],
        ["Policy loss · by epoch", epochs.map((e) => e.payload.policy)],
        ["Value loss · by epoch", epochs.map((e) => e.payload.value)],
      ].map(([label, vs]) =>
        vs.length ? (
          <div key={label}>
            <h3>{label}</h3>
            <div className="bars">
              {vs.map((v, i) => (
                <span key={i} title={String(v)}>
                  <i
                    style={{
                      height: Math.max(1, (68 * v) / Math.max(...vs, 0.001)),
                    }}
                  />
                  {fmt(v)}
                </span>
              ))}
            </div>
          </div>
        ) : null,
      )}
    </>
  );
}
function App() {
  const [d, set] = useState(),
    [error, err] = useState(""),
    [selected, pick] = useState(),
    [events, log] = useState([]),
    [busy, wait] = useState(false);
  const [form, change] = useState({
    kind: "cycle",
    objective: "gold",
    games: 8,
    deck: "red",
    stake: 8,
  });
  const job = d?.jobs.find((j) => j.id === selected) ?? d?.jobs[0];
  const id = job?.id;
  useEffect(() => {
    let active = true,
      timer;
    async function refresh() {
      try {
        let data = await api("monitor");
        if (active) set(data);
        if (id) {
          let rows = await api("events?limit=500&job=" + id);
          if (active) log(rows);
        }
      } catch (e) {
        if (active) err(String(e));
      } finally {
        if (active) timer = setTimeout(refresh, 2500);
      }
    }
    refresh();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [id]);
  async function send(path, body) {
    wait(true);
    err("");
    try {
      let result = await api(path, body);
      set(await api("monitor"));
      if (result.id) pick(result.id);
    } catch (e) {
      err(String(e));
    } finally {
      wait(false);
    }
  }
  function field(key, label, values) {
    return (
      <label>
        {label}
        <select
          value={form[key]}
          onChange={(e) =>
            change({
              ...form,
              [key]: key === "stake" ? Number(e.target.value) : e.target.value,
            })
          }
        >
          {values.map((v, i) => (
            <option key={v} value={key === "stake" ? i + 1 : v}>
              {v}
            </option>
          ))}
        </select>
      </label>
    );
  }
  const finding = d?.findings.find((e) => e.job === id)?.payload;
  const result = d?.results.find((e) => e.job === id)?.payload;
  return (
    <main>
      <header className="spread">
        <div>
          <h1>
            <em>♠</em> Balatro Lab
          </h1>
          <small>Local research console</small>
        </div>
        <div className="right">
          <strong>{d?.worker ? "● Worker online" : "○ Worker offline"}</strong>
          <div>
            {d?.agent} ·{" "}
            {d?.autonomy
              ? "Continuous · " + d.schedule.delay + "s idle interval"
              : "Manual queue"}
          </div>
        </div>
      </header>
      {error && (
        <p className="error" onClick={() => err("")}>
          {error}
        </p>
      )}
      {d && (
        <>
          <section className="meters">
            <Meter label="CPU" value={d.cpu} />
            <Meter label="Memory" value={d.ram} />
            <Meter label="GPU" value={d.gpu} />
            <Meter
              label="VRAM"
              value={(100 * d.used) / (d.total || 1)}
              text={
                d.total
                  ? fmt(d.used / 1024) + " / " + fmt(d.total / 1024) + " GB"
                  : "—"
              }
            />
          </section>
          <section className="controls">
            {field("kind", "Task", ["cycle", "benchmark", "train"])}
            {field("objective", "Objective", ["gold", "endless"])}
            {field("deck", "Deck", decks)}
            {field("stake", "Stake", stakes)}
            <label>
              Games
              <input
                min="2"
                max="128"
                type="number"
                value={form.games}
                onChange={(e) =>
                  change({ ...form, games: Number(e.target.value) })
                }
              />
            </label>
            <button disabled={busy} onClick={() => send("jobs", form)}>
              Queue job
            </button>
            <button
              className="alt"
              disabled={busy}
              onClick={() =>
                send(
                  "autonomy",
                  d.autonomy ? null : { ...form, kind: "cycle", delay: 60 },
                )
              }
            >
              {d.autonomy ? "Pause cycles" : "Start cycles"}
            </button>
          </section>
          <article>
            <aside>
              <section>
                <h2>Experiments</h2>
                <div className="scroll">
                  {d.jobs.map((j) => (
                    <button
                      className={"job " + (id === j.id ? "active" : "")}
                      key={j.id}
                      onClick={() => pick(j.id)}
                    >
                      <div className="spread">
                        <b>
                          #{j.id} · {j.spec.kind}
                        </b>
                        <strong>{j.status}</strong>
                      </div>
                      <small>
                        {j.spec.deck} · {stakes[j.spec.stake - 1]} ·{" "}
                        {j.spec.objective === "gold" ? "win rate" : "endless"}
                      </small>
                      {j.status === "running" && (
                        <div>
                          {j.latest.stage}{" "}
                          <progress value={j.latest.progress ?? undefined} />
                        </div>
                      )}
                    </button>
                  ))}
                </div>
              </section>
              <section>
                <h2>Model registry</h2>
                {d.models.map((m) => (
                  <div key={m.id} className="model">
                    <div>
                      #{m.job} · {m.payload.objective} · {m.payload.device}
                    </div>
                    <small>
                      {m.payload.sha256.slice(0, 12)} · {m.payload.epoch} epochs
                    </small>
                    <button
                      className="alt"
                      disabled={busy}
                      onClick={() =>
                        send("models/" + m.job + "/evaluate", {
                          ...form,
                          kind: "benchmark",
                          objective: m.payload.objective,
                        })
                      }
                    >
                      Evaluate
                    </button>
                  </div>
                ))}
              </section>
            </aside>
            <div>
              {job ? (
                <>
                  <section>
                    <div className="spread">
                      <h2>
                        Run #{id} · {job.spec.deck} deck /{" "}
                        {stakes[job.spec.stake - 1]} stake
                      </h2>
                      {["queued", "running"].includes(job.status) && (
                        <button
                          className="alt"
                          onClick={() => send("jobs/" + id + "/stop", {})}
                        >
                          Stop job
                        </button>
                      )}
                    </div>
                    {finding && (
                      <>
                        <h3>
                          Hypothesis ·{" "}
                          {finding.retained ? "Retained" : "Inactive"}
                        </h3>
                        <p>{finding.hypothesis}</p>
                        <h3>Qwen review · unverified</h3>
                        <p>{finding.conclusion}</p>
                        <h3>Next proposal</h3>
                        <p>{finding.next_hypothesis}</p>
                      </>
                    )}
                    <Compare r={result} />
                    {result?.different_traces != null && (
                      <p>
                        Action sequences changed on {result.different_traces} of{" "}
                        {result.baseline.n} seeds.
                      </p>
                    )}
                    {finding && (
                      <details>
                        <summary>Executed policy</summary>
                        <pre>{JSON.stringify(finding.program, null, 2)}</pre>
                      </details>
                    )}
                    <Plot events={events.filter((e) => e.job === id)} />
                  </section>
                  <section>
                    <h2>Recent comparisons</h2>
                    <p>
                      Same objective, deck, stake and split. Inspect the policy
                      and seed count before comparing runs.
                    </p>
                    <table>
                      <thead>
                        <tr>
                          <th>Run</th>
                          <th>Seeds</th>
                          <th>Win rate</th>
                          <th>Mean ante</th>
                          <th>Mean score</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.results
                          .filter((e) => {
                            const s = d.jobs.find((j) => j.id === e.job)?.spec;
                            return (
                              s?.deck === job.spec.deck &&
                              s?.stake === job.spec.stake &&
                              s?.objective === job.spec.objective &&
                              e.payload.split === result?.split
                            );
                          })
                          .slice(0, 10)
                          .map((e) => {
                            const c = e.payload.candidate;
                            return (
                              <tr key={e.id}>
                                <td>#{e.job}</td>
                                <td>{c.n}</td>
                                <td>{pct(c.win_rate)}</td>
                                <td>{fmt(c.mean_ante)}</td>
                                <td>{fmt(c.mean_score)}</td>
                              </tr>
                            );
                          })}
                      </tbody>
                    </table>
                  </section>
                  <section>
                    <h2>Event log</h2>
                    <div className="scroll">
                      {events
                        .filter((e) => e.job === id)
                        .map((e) => (
                          <details key={e.id}>
                            <summary>
                              {new Date(e.created * 1000).toLocaleTimeString()}{" "}
                              · {e.kind} {e.payload.error ? "⚠" : ""}
                            </summary>
                            <pre>{JSON.stringify(e.payload, null, 2)}</pre>
                          </details>
                        ))}
                    </div>
                  </section>
                </>
              ) : (
                <section>Queue an experiment to begin.</section>
              )}
            </div>
          </article>
        </>
      )}
    </main>
  );
}
createRoot(document.getElementById("root")).render(<App />);
