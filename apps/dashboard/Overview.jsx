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
  const recap = o?.recap;
  const latest = recap?.latest;
  const player = (entry) => entry?.kind === "agent" || entry?.kind === "planning"
    ? "Sandbox · " + entry.kind
    : entry?.job ? model(entry.model) : "Reference program";
  return (
    <div className="workspace">
      <div className="stack">
        <Direction live={live} />
        {recap && <Panel icon={Layers} title="Last 24 hours">
          <div className="recap-stats">
            {[[recap.measured,"Measured"],[recap.promotions,"Promoted"],[recap.failed,"Failed"],[recap.hours,"Run hours"]]
              .map(([amount,label]) => <div key={label}><strong>{amount}</strong><small>{label}</small></div>)}
          </div>
          <div className="row"><strong>Promotion</strong><small>{recap.auto ? "Automatic after verification" : "Observation only"}</small></div>
          {latest && <><div className="row"><Link job={latest.job}>Latest outcome</Link>
            <b>{latest.lifecycle || latest.failure || latest.effect}</b></div>
            {latest.measured?.confirmation_delta != null && <small>Confirmation · {latest.measured.metric === "won"
              ? pct(latest.measured.confirmation_delta) + " win-rate change" : latest.measured.confirmation_delta.toFixed(2) + " ante change"}</small>}</>}
          {recap.last_change && <div className="row"><Link job={recap.last_change.job}>{recap.last_change.kind}</Link>
            <small>{date(recap.last_change.created)}</small></div>}
          <small>{recap.runtime} timing studies · {recap.rollbacks} rollbacks · {recap.attempted} jobs</small>
        </Panel>}
        {error && <p role="alert">{error}</p>}
        <Panel
          title="Exploration history"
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
        {Object.entries(o?.reference_history || {}).map(([objective, rows]) => rows.length > 0 && (
          <Panel key={objective} title={objective === "gold" ? "Fixed reference · Gold Stake" : "Fixed reference · Endless"} icon={ChartNoAxesCombined}>
            <div className="row">
              <Link job={rows[0].job}>Latest tested version</Link>
              <strong>{objective === "gold" ? pct(rows[0].win_rate) + " wins" : rows[0].mean_ante.toFixed(2) + " mean ante"}</strong>
            </div>
            <Trend rows={rows} field={objective === "gold" ? "win_rate" : "mean_ante"} />
            <small>One fixed game per deck at stake 8. Repeated seeds are for tracking only.</small>
          </Panel>
        ))}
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
                  {player(versions?.gold)}{" "}
                  <Link job={versions?.gold?.job} />
                </>
              ),
              Endless: (
                <>
                  {player(versions?.endless)}{" "}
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
