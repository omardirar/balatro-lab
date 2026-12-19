import React from "react";
import { ChartNoAxesCombined, TriangleAlert, Layers } from "lucide-react";
import { useQuery } from "./api";
import { Panel, Trend, Link, config, pct, model, Facts, date } from "./shared";
import { Direction } from "./Session";
import { Telemetry } from "./Telemetry";
import { Finding, Timeline } from "./Scientist";
import Digests from "./Digests";
export default function Overview({ live, health }) {
  const { data: o, error } = useQuery("overview", live.revision);
  const s = live.state;
  const standard = o?.recent.filter((r) => r.objective === "gold") || [];
  const versions = o?.universal_incumbents;
  return (
    <div className="workspace">
      <div className="stack">
        <Direction live={live} />
        {error && <p role="alert">{error}</p>}
        <Panel
          title="Development performance"
          icon={ChartNoAxesCombined}
          extra={
            <a className="link" href="#mastery">
              Mastery ↗
            </a>
          }
        >
          <div className="row">
            <strong>Mean ante</strong>
            <small>Recent standard candidates</small>
          </div>
          <Trend rows={standard} />
          <small>
            Each point is one experiment. Decks, stakes and policies can vary.
          </small>
        </Panel>
        <Finding finding={s?.latest_finding} />
        <Digests />
      </div>
      <div className="stack">
        <Telemetry health={health} />
        <Panel
          icon={TriangleAlert}
          title="Weakest configurations"
          extra={
            <a className="link" href="#experiments">
              History ↗
            </a>
          }
        >
          {o?.weakest.map((row) => (
            <div className="line" key={row.job}>
              <Link job={row.job}>{config(row)}</Link>
              <small>
                {row.cohort} · {row.n} games
              </small>
              <b>{pct(row.win_rate)}</b>
            </div>
          ))}
          {!o?.weakest.length && (
            <p className="muted">No standard results yet.</p>
          )}
          <div className="row foot">
            <span>{o?.regressions ?? "—"} regressions</span>
            <a href="#experiments/failed">
              {o?.counts.failed ?? 0} failed jobs ↗
            </a>
          </div>
        </Panel>
        <Panel title="Universal incumbent" icon={Layers}>
          <Facts
            items={{
              Standard: (
                <>
                  {model(versions?.gold?.model)}{" "}
                  <Link job={versions?.gold?.job} />
                </>
              ),
              Endless: (
                <>
                  {model(versions?.endless?.model)}{" "}
                  <Link job={versions?.endless?.job} />
                </>
              ),
              "Last decision": date(s?.last_decision?.created),
              "Last completed": date(s?.last_success?.created),
            }}
          />
          {s?.last_failure && (
            <div className="row foot">
              <small>Last failure · {date(s.last_failure.created)}</small>
              <Link job={s.last_failure.job} />
            </div>
          )}
        </Panel>
        <Timeline events={live.events.slice(0, 5)} />
      </div>
    </div>
  );
}
