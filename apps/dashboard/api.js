import { useEffect, useState, useRef } from "react";
export async function api(path, body, signal) {
  const response = await fetch("/api/lab/" + path, {
    signal,
    cache: "no-store",
    ...(body !== undefined
      ? {
          method: "POST",
          headers: {
            "x-lab-action": "confirm",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
        }
      : {}),
  });
  const data = await response.json();
  if (!response.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : data.detail?.[0]?.msg || "Request failed " + response.status,
    );
  return data;
}
export function useQuery(path, version = 0, interval = 0) {
  const [result, set] = useState({});
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer;
    async function refresh() {
      try {
        const data = await api(path, undefined, controller.signal);
        if (!controller.signal.aborted) set({ path, data });
      } catch (e) {
        if (!controller.signal.aborted)
          set((old) => ({
            path,
            error: e.message,
            data: old.path === path ? old.data : null,
          }));
      }
      if (interval && !controller.signal.aborted)
        timer = setTimeout(refresh, interval);
    }
    refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [path, version, interval]);
  return result.path === path ? result : {};
}
export function usePage(path, filters, version) {
  const search = new URLSearchParams(
    Object.entries(filters).filter(([, v]) => v),
  ).toString();
  const [cursor, move] = useState({ search, stack: [] });
  const stack = cursor.search === search ? cursor.stack : [];
  const before = stack.at(-1);
  const result = useQuery(
    path + "?" + search + (before ? "&before=" + before : ""),
    before ? 0 : version,
  );
  return {
    ...result,
    items: result.data?.items || [],
    older: result.data?.before
      ? () => move({ search, stack: [...stack, result.data.before] })
      : null,
    newer: before ? () => move({ search, stack: stack.slice(0, -1) }) : null,
  };
}
export function useLive() {
  const [live, set] = useState({ events: [], revision: 0, connected: false });
  const generation = useRef(0);
  useEffect(() => {
    let cursor,
      stream,
      timeout,
      retry,
      closed = false,
      delay = 1000;
    function reconnect() {
      stream?.close();
      clearTimeout(timeout);
      clearTimeout(retry);
      if (closed) return;
      set((prev) => ({
        ...prev,
        connected: false,
        error: "Live feed interrupted. Reconnecting…",
      }));
      retry = setTimeout(connect, delay);
      delay = Math.min(delay * 2, 30000);
    }
    function watch() {
      clearTimeout(timeout);
      timeout = setTimeout(reconnect, 25000);
    }
    function connect() {
      stream = new EventSource(
        "/api/lab/stream" + (cursor != null ? "?after=" + cursor : ""),
      );
      watch();
      stream.onerror = reconnect;
      stream.onmessage = (e) => {
        const { state, activity, cursor: id } = JSON.parse(e.data);
        watch();
        delay = 1000;
        if (state.generation < generation.current) return;
        const initial = cursor == null;
        generation.current = state.generation;
        cursor = id;
        set((prev) => ({
          connected: true,
          state,
          at: Date.now(),
          events: [...activity.toReversed(), ...prev.events].slice(0, 60),
          revision:
            prev.revision +
            Number(
              !initial &&
                activity.some((ev) =>
                  ["done", "failed", "withdrawn", "cancelled"].includes(
                    ev.kind,
                  ),
                ),
            ),
        }));
      };
    }
    connect();
    return () => {
      closed = true;
      stream.close();
      clearTimeout(timeout);
      clearTimeout(retry);
    };
  }, []);
  async function control(action) {
    const state = await api("control/research", { action });
    if (state.generation < generation.current) return;
    generation.current = state.generation;
    set((prev) => ({
      ...prev,
      state: {
        ...prev.state,
        mode: state.mode,
        phase: state.phase,
        generation: state.generation,
        job_status: state.job_status,
        error: state.error,
        experiment: action === "stop" ? null : prev.state?.experiment,
      },
    }));
  }
  return { ...live, control };
}
