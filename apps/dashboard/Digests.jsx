import React, { useState } from "react";
import { Newspaper } from "lucide-react";
import { useQuery } from "./api";
import { Panel, Link, date, config, fmt } from "./shared";
export default function Digests() {
  const [open, set] = useState(false);
  const { data, error } = useQuery(open ? "digests?limit=50" : null);
  return (
    <Panel
      title="Research digests"
      icon={Newspaper}
      extra={
        <button aria-expanded={open} onClick={() => set(!open)}>
          {open ? "Close" : "View reports"}
        </button>
      }
    >
      {open &&
        (error ||
          (data?.items.length === 0 && "No reports yet.") ||
          data?.items.map((d) => (
            <details key={d.id}>
              <summary>
                {date(d.created)} · {d.runs} experiments · {d.failures.length}{" "}
                failures
              </summary>
              <p>
                {d.memory} memory entries · {d.counts?.model || 0} new models
              </p>
              <strong>Measurements</strong>
              {d.changes.map((r) => (
                <div className="row" key={r.job}>
                  <Link job={r.job}>{config(r)}</Link>
                  <span>
                    {r.objective === "endless"
                      ? "Ante " + fmt(r.mean_ante)
                      : r.wins + "/" + r.n + " wins"}{" "}
                    · {r.direction}
                  </span>
                </div>
              ))}
              {d.failures.length > 0 && (
                <p>
                  Failed{" "}
                  {d.failures.map((j) => (
                    <Link job={j} key={j} />
                  ))}
                </p>
              )}
              <p>{d.research?.direction?.question}</p>
              {d.next && <p>Qwen’s next question · {d.next.text}</p>}
            </details>
          )))}
    </Panel>
  );
}
