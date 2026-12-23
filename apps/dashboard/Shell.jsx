import React, { useEffect, useState } from "react";
import {
  LayoutDashboard,
  FlaskConical,
  Microscope,
  Grid3x3,
  BookOpen,
  Spade,
  Radio,
} from "lucide-react";
import { useLive, useQuery } from "./api";
import { Controls } from "./Session";
import { Services } from "./Telemetry";
import Overview from "./Overview";
import Scientist from "./Scientist";
import Experiments from "./Experiments";
import Mastery from "./Mastery";
import Memory from "./Memory";
const tabs = [
  ["Overview", LayoutDashboard, Overview],
  ["Scientist", Microscope, Scientist],
  ["Experiments", FlaskConical, Experiments],
  ["Mastery", Grid3x3, Mastery],
  ["Memory", BookOpen, Memory],
];
export default function Shell() {
  const [route, setRoute] = useState(location.hash);
  useEffect(() => {
    const update = () => {
      setRoute(location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  const [slug, id] = route.slice(1).split("/");
  const [tab, , View] =
    tabs.find(([name]) => name.toLowerCase() === slug) || tabs[0];
  const live = useLive(),
    health = useQuery("health", 0, 15000);
  return (
    <>
      <aside>
        <a className="brand" href="#overview">
          <Spade />
          Balatro <em>Lab</em>
        </a>
        <nav>
          {tabs.map(([name, Icon]) => (
            <a
              href={"#" + name.toLowerCase()}
              aria-current={tab === name ? "page" : undefined}
              key={name}
            >
              <Icon />
              {name}
            </a>
          ))}
        </nav>
        <div className="systems">
          <div className="micro">System status</div>
          <Services live={live} health={health} />
          <div className="engine">
            {health.data?.ollama?.resident?.join(" · ") || health.data?.ollama?.model || "Research model"}
            <small>{health.data?.ollama?.resident?.length ? "Loaded locally" : "Configured planner"}</small>
          </div>
        </div>
      </aside>
      <main>
        <header>
          <div>
            <h1>{tab}</h1>
            <span className="sync">
              <Radio />
              {live.connected ? "Live" : "Connecting"}
            </span>
          </div>
          {["Overview", "Scientist"].includes(tab) ? (
            <Controls live={live} />
          ) : (
            <a className="session" href="#overview">
              {live.connected ? live.state.phase : "Disconnected"}
            </a>
          )}
        </header>
        {live.error && (
          <div className="warning" role="alert">
            {live.error}{" "}
            {live.at && "Last update " + new Date(live.at).toLocaleTimeString()}
          </div>
        )}
        {live.connected && !live.state.worker && (
          <div className="warning">
            Worker heartbeat is stale. Showing the last recorded state.
          </div>
        )}
        <View
          live={live}
          health={health}
          filter={id}
          id={/^\d+$/.test(id) ? Number(id) : null}
        />
        <div className="mobile">
          <Services live={live} health={health} />
        </div>
      </main>
    </>
  );
}
