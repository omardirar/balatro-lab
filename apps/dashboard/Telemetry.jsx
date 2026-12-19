import React from "react";
import { Cpu, HardDrive, MemoryStick, Activity, Microchip } from "lucide-react";
import { Panel, fmt, date } from "./shared";
export function Services({ live, health }) {
  const h = health.data;
  return (
    <div className="services">
      {[
        ["API", live.connected],
        ["Worker", live.connected && live.state?.worker],
        ["Ollama", !health.error && h?.ollama?.available],
      ].map(([label, ok]) => (
        <span key={label}>
          <i className={ok ? "online" : ""} />
          {label} <small>{ok ? "Online" : "Unavailable"}</small>
        </span>
      ))}
    </div>
  );
}
export function Telemetry({ health }) {
  const h = health.data;
  const gb = (n) => fmt(n / 2 ** 30, 1) + " GB";
  return (
    <Panel
      title="System resources"
      icon={Activity}
      extra={<small>{date(h?.sampled_at)}</small>}
    >
      {!h || health.error || h.stale ? (
        <p className="muted">
          {health.error || "Awaiting a fresh worker sample."}
        </p>
      ) : (
        <>
          {[
            [
              Microchip,
              "GPU",
              h.gpu,
              h.temperature != null ? fmt(h.temperature) + " °C" : "",
            ],
            [
              MemoryStick,
              "VRAM",
              h.total && h.used != null ? (h.used / h.total) * 100 : null,
              h.used != null ? gb(h.used * 2 ** 20) : "",
            ],
            [Cpu, "CPU", h.cpu, ""],
            [
              MemoryStick,
              "RAM",
              h.ram,
              h.ram_total ? gb((h.ram_total * h.ram) / 100) : "",
            ],
            [
              HardDrive,
              "Disk",
              h.disk_total ? 100 - (100 * h.disk_free) / h.disk_total : null,
              h.disk_free != null ? gb(h.disk_free) + " free" : "",
            ],
          ].map(([Icon, k, v, info]) => (
            <div className="sensor" key={k}>
              <span>
                <Icon />
                {k}
              </span>
              <progress value={v || 0} max="100" aria-label={k} />
              <b>{v == null ? "—" : fmt(v, 0) + "%"}</b>
              <small>{info}</small>
            </div>
          ))}
          <div className="row foot">
            <small>Worker tree</small>
            <small>
              {fmt(h.process_cpu)}% CPU ·{" "}
              {h.process_rss ? fmt(h.process_rss / 2 ** 20, 0) + " MiB" : "—"}{" "}
              RSS
            </small>
          </div>
        </>
      )}
    </Panel>
  );
}
