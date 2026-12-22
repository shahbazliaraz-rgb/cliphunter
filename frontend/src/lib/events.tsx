"use client";
/** One shared WebSocket to the API; components subscribe to live events (job progress, exports…). */
import * as React from "react";
import { wsUrl } from "./api";

export interface LiveEvent {
  event: string;
  ts: number;
  [k: string]: any;
}

type Listener = (e: LiveEvent) => void;

const EventsCtx = React.createContext<{ subscribe: (fn: Listener) => () => void; connected: boolean } | null>(null);

export function EventsProvider({ children }: { children: React.ReactNode }) {
  const listeners = React.useRef(new Set<Listener>());
  const [connected, setConnected] = React.useState(false);

  React.useEffect(() => {
    let ws: WebSocket | null = null;
    let retry = 0;
    let stop = false;
    let ping: ReturnType<typeof setInterval> | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const connect = () => {
      if (stop) return;
      ws = new WebSocket(wsUrl());
      ws.onopen = () => {
        retry = 0;
        setConnected(true);
        ping = setInterval(() => ws?.readyState === 1 && ws.send("ping"), 25000);
      };
      ws.onmessage = (m) => {
        try {
          const e = JSON.parse(m.data) as LiveEvent;
          listeners.current.forEach((fn) => fn(e));
        } catch {}
      };
      ws.onclose = () => {
        setConnected(false);
        clearInterval(ping);
        if (!stop) timer = setTimeout(connect, Math.min(10000, 500 * 2 ** retry++));
      };
      ws.onerror = () => ws?.close();
    };
    connect();
    return () => {
      stop = true;
      clearInterval(ping);
      clearTimeout(timer);
      ws?.close();
    };
  }, []);

  const subscribe = React.useCallback((fn: Listener) => {
    listeners.current.add(fn);
    return () => void listeners.current.delete(fn);
  }, []);

  return <EventsCtx.Provider value={{ subscribe, connected }}>{children}</EventsCtx.Provider>;
}

export function useConnected() {
  return React.useContext(EventsCtx)?.connected ?? false;
}

/** Subscribe to live events; `filter` is an event-name prefix or a predicate. */
export function useLiveEvents(handler: Listener, filter?: string | ((e: LiveEvent) => boolean)) {
  const ctx = React.useContext(EventsCtx);
  const ref = React.useRef(handler);
  const fref = React.useRef(filter);
  ref.current = handler;
  fref.current = filter;
  React.useEffect(() => {
    if (!ctx) return;
    return ctx.subscribe((e) => {
      const f = fref.current;
      if (typeof f === "string" && !e.event.startsWith(f)) return;
      if (typeof f === "function" && !f(e)) return;
      ref.current(e);
    });
  }, [ctx]);
}

/** Turns a project.* live event into a patch for a Project object (null if not a project event). */
export function projectPatch(e: LiveEvent): Record<string, unknown> | null {
  if (!e.project_id) return null;
  if (e.event === "project.progress") return { stage: e.stage, progress: e.progress, message: e.message, status: "processing" };
  if (e.event === "project.updated") {
    const out: Record<string, unknown> = {};
    for (const k of ["status", "stage", "progress", "error", "message"]) if (k in e) out[k] = e[k];
    return out;
  }
  if (e.event === "project.ready") return { status: "ready", progress: 1, stage: "done" };
  return null;
}

/** Events after which a project should be re-fetched in full. */
export const PROJECT_RELOAD_EVENTS = ["project.ready", "project.created", "project.deleted", "project.rescored", "job.failed"];
