import React, { useState } from "react";
import { Grid3x3, ChartLine } from "lucide-react";
import { useQuery } from "./api";
import {
  Panel,
  Link,
  Filter,
  Facts,
  Trend,
  config,
  model,
  decks,
  stakes,
  fmt,
  pct,
  ci,
  date,
} from "./shared";
export default function Mastery({ live }) {
  const [group, study] = useState("adaptive"),
    [goal, choose] = useState("gold"),
    [index, select] = useState(null);
  const { data, error } = useQuery(
    "matrix?objective=" + goal + "&cohort=" + group,
    live.revision,
  );
  const win = goal === "gold";
  const value = (s) => (win ? pct(s.win_rate) : fmt(s.mean_ante, 1));
  const metric = win ? "Win rate" : "Mean ante";
  const cell = data?.cells[index],
    r = cell?.sample;
  return (
    <div className="matrix-layout">
      <Panel
        icon={Grid3x3}
        title="Configuration map"
        extra={<small>{data?.measured ?? "—"} / 120 measured</small>}
      >
        <div className="filters">
          <Filter
            label="Study"
            all={false}
            value={group}
            onChange={study}
            options={["adaptive", "development", "heldout", "qualification"]}
          />
          <Filter
            label="Objective"
            all={false}
            value={goal}
            onChange={choose}
            options={[
              ["gold", "Standard wins"],
              ["endless", "Endless ante"],
            ]}
          />
        </div>
        <div className="row legend">
          <small>{metric} · Latest candidate</small>
          <small>— Unmeasured · ↓ Regression</small>
        </div>
        {error && <p role="alert">{error}</p>}
        <div className="coverage">
          <div className="stake-row">
            <span />
            {stakes.map((s) => (
              <small key={s}>{s}</small>
            ))}
          </div>
          {decks.map((d, i) => (
            <div className="coverage-row" key={d}>
              <strong>{d}</strong>
              {stakes.map((s, j) => {
                const key = i * 8 + j,
                  row = data?.cells[key]?.sample;
                const heat = row
                  ? Math.min(
                      4,
                      Math.ceil(4 * (win ? row.win_rate : row.mean_ante / 12)),
                    )
                  : null;
                return (
                  <button
                    className={"cell heat" + heat}
                    key={s}
                    aria-label={
                      d +
                      " " +
                      s +
                      " " +
                      (row ? value(row) + " " + row.n + " games" : "unmeasured")
                    }
                    aria-pressed={key === index}
                    onClick={() => {
                      select(key);
                      if (innerWidth < 1080)
                        document
                          .getElementById("selected-cell")
                          .scrollIntoView({ block: "start" });
                    }}
                  >
                    <span className="mobile">{s}</span>
                    {row ? (
                      <>
                        <b>
                          {row.regression ? "↓ " : ""}
                          {value(row)}
                        </b>
                        <small>n={row.n}</small>
                      </>
                    ) : (
                      "—"
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </Panel>
      <div id="selected-cell">
        <Panel
          icon={ChartLine}
          title={cell ? config(cell) : "Configuration detail"}
        >
          {!cell ? (
            <p className="muted">
              Select a deck and stake to inspect its evidence.
            </p>
          ) : r ? (
            <>
              <strong>Latest experimental measurement</strong>
              <Facts
                items={{
                  [metric]: value(r),
                  "Win interval · 95%": ci(r),
                  Games: r.n,
                  Outcome: r.direction,
                  Model: model(r.model),
                  Evaluated: date(r.at),
                  "Mean score": fmt(r.mean_score),
                  "Peak hand": fmt(r.peak),
                }}
              />
              <Link job={r.job}>Experiment #{r.job}</Link>
              <Trend rows={cell.trend} field={win ? "win_rate" : "mean_ante"} />
              {r.n < 32 && (
                <p className="muted">
                  Small sample. Interpret the interval alongside the point
                  estimate.
                </p>
              )}
              {cell.trend.map((t) => (
                <div key={t.job} className="row">
                  <Link job={t.job} />
                  <small>
                    {date(t.at)} · n={t.n}
                  </small>
                  <span>{value(t)}</span>
                </div>
              ))}
            </>
          ) : (
            <p>Insufficient evidence. No measurement in this study.</p>
          )}
          <div className="foot">
            <strong>Current universal incumbent</strong>
            <p>
              {model(data?.incumbent.model)} <Link job={data?.incumbent.job} />
            </p>
            {cell?.screen ? (
              <p>
                Transfer screen · {metric} {value(cell.screen)} ·{" "}
                {cell.screen.n} pairs · 95% win interval {ci(cell.screen)}
              </p>
            ) : (
              <small>
                No incumbent transfer measurement in this selection.
              </small>
            )}
          </div>
        </Panel>
      </div>
    </div>
  );
}
