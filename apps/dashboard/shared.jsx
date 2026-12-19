import React from "react";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";
export const decks =
  "red blue yellow green black magic nebula ghost abandoned checkered zodiac painted anaglyph plasma erratic".split(
    " ",
  );
export const stakes = "White Red Green Black Blue Purple Orange Gold".split(
  " ",
);
export const title = (s) =>
  s?.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
export const fmt = (n, d = 2) =>
  n == null
    ? "—"
    : Number(n).toLocaleString("en-GB", { maximumFractionDigits: d });
export const pct = (n) => (n == null ? "—" : fmt(n * 100, 1) + "%");
export const date = (t) =>
  t
    ? new Date(t * 1000).toLocaleString("en-GB", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
export const config = (s) =>
  s ? title(s.deck) + " · " + stakes[s.stake - 1] + " Stake" : "—";
export const objective = (s) => (s === "endless" ? "Endless" : "Standard");
export const ci = (row) => row?.ci95?.map(pct).join(" – ") || "—";
export const model = (id) => (id ? "Model #" + id : "Heuristic");
export function Link({ job, children }) {
  return job ? (
    <a className="link" href={"#experiments/" + job}>
      {children || "#" + job}
      <ArrowUpRight size={14} />
    </a>
  ) : null;
}
export function Panel({ icon: Icon, title, extra, children, className = "" }) {
  return (
    <section className={"panel " + className}>
      <div className="heading">
        <h2>
          {Icon && <Icon />}
          {title}
        </h2>
        {extra}
      </div>
      {children}
    </section>
  );
}
export function Badge({ children, tone = "" }) {
  return <span className={"badge " + tone}>{children}</span>;
}
export function Facts({ items }) {
  return (
    <dl>
      {Object.entries(items).map(([key, v]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
export function Pager({ page }) {
  return (
    <>
      {page.error ? (
        <p role="alert">{page.error}</p>
      ) : !page.data ? (
        <p>Loading…</p>
      ) : !page.items.length ? (
        <p className="muted">No matching records.</p>
      ) : null}
      {(page.newer || page.older) && (
        <div className="row">
          <button disabled={!page.newer} onClick={page.newer}>
            <ChevronLeft />
            Newer
          </button>
          <button disabled={!page.older} onClick={page.older}>
            Older
            <ChevronRight />
          </button>
        </div>
      )}
    </>
  );
}
export function Filter({ label, value, options, onChange, all = true }) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {all && <option value="">{label}</option>}
      {options.map((item) => {
        const [key, name] = Array.isArray(item) ? item : [item, title(item)];
        return (
          <option value={key} key={key}>
            {name}
          </option>
        );
      })}
    </select>
  );
}
export function Filters({ values, set, options }) {
  return (
    <div className="filters">
      {Object.entries(options).map(([key, [label, items]]) => {
        const update = (v) => set({ ...values, [key]: v });
        return items ? (
          <Filter
            key={key}
            label={label}
            options={items}
            value={values[key] || ""}
            onChange={update}
          />
        ) : (
          <input
            type="search"
            key={key}
            maxLength="120"
            placeholder={label}
            aria-label={label}
            value={values[key] || ""}
            onChange={(e) => update(e.target.value)}
          />
        );
      })}
    </div>
  );
}
export const configFilters = {
  deck: ["All decks", decks],
  stake: ["All stakes", stakes.map((s, i) => [i + 1, s])],
};
export function Trend({ rows, field = "mean_ante" }) {
  const values = rows.slice().reverse();
  if (values.length < 2)
    return (
      <p className="muted">At least two measurements are needed for a trend.</p>
    );
  const max =
    field === "win_rate"
      ? 1
      : Math.max(1, ...values.map((v) => Math.ceil(v[field])));
  const x = (i) => 8 + (i * 484) / (values.length - 1);
  const y = (v) => 120 - (v[field] * 110) / max;
  const label = (v) => (field === "win_rate" ? pct(v) : fmt(v));
  return (
    <div className="trend">
      <div>
        {[max, max / 2, 0].map((v) => (
          <small key={v}>{label(v)}</small>
        ))}
      </div>
      <svg
        viewBox="0 0 500 130"
        preserveAspectRatio="none"
        role="img"
        aria-label={title(field) + " by experiment"}
      >
        {[10, 65, 120].map((v) => (
          <path
            key={v}
            d={"M0 " + v + "H500"}
            stroke="var(--line)"
            strokeDasharray="4 4"
          />
        ))}
        <polyline
          points={values.map((v, i) => x(i) + "," + y(v)).join(" ")}
          stroke="var(--accent)"
          strokeWidth="2"
          fill="none"
        />
        {values.map((v, i) => (
          <circle
            key={v.job}
            cx={x(i)}
            cy={y(v)}
            r="3.6"
            fill={v.regression ? "var(--red)" : "var(--accent)"}
          >
            <title>
              #{v.job} · {label(v[field])} · {v.n} games
            </title>
          </circle>
        ))}
      </svg>
      <footer>
        <Link job={values[0].job} />
        <small>Experiment</small>
        <Link job={values.at(-1).job} />
      </footer>
    </div>
  );
}
