import { useEffect, useRef } from "react";
import { useAuth } from "./auth";

export interface FLEvent {
  seq: number;
  ts: number;
  type: string;
  [k: string]: unknown;
}

/** Live aggregator events over WebSocket, with automatic reconnect. */
export function useAggregatorEvents(onEvent: (e: FLEvent) => void) {
  const cb = useRef(onEvent);
  cb.current = onEvent;
  const token = useAuth((s) => s.access);
  useEffect(() => {
    if (!token) return;
    let ws: WebSocket | null = null;
    let since = 0;
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/svc/aggregator/api/ws?token=${encodeURIComponent(token)}&since=${since}`);
      ws.onmessage = (m) => {
        const e = JSON.parse(m.data) as FLEvent;
        since = Math.max(since, e.seq);
        cb.current(e);
      };
      ws.onclose = () => {
        if (!closed) timer = setTimeout(connect, 2000);
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [token]);
}
