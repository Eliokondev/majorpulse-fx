import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE } from "../utils/api";
import { play } from "../utils/sound";
import type { StreamEvent } from "../types/api";

const EVENTS: StreamEvent["event"][] = ["hello", "heartbeat", "scan", "signal", "resolution", "briefing", "admin"];
const POLL_MS = 30_000;

export interface LiveStream {
  connected: boolean;
  mode: "sse" | "polling";
  lastBeat: number | null;
  version: number; // bumps on every data-changing event so tabs refetch
  events: StreamEvent[];
}

/** Server-sent events with a polling fallback when the stream cannot stay open. */
export function useLiveStream(): LiveStream {
  const [state, setState] = useState<LiveStream>({ connected: false, mode: "sse", lastBeat: null, version: 0, events: [] });
  const failures = useRef(0);

  useEffect(() => {
    let es: EventSource | null = null;
    let poll: number | null = null;
    let closed = false;

    const startPolling = () => {
      if (poll != null) return;
      setState((s) => ({ ...s, mode: "polling" }));
      poll = window.setInterval(async () => {
        try {
          const r = await fetch(`${API_BASE}/api/health`);
          setState((s) => ({ ...s, connected: r.ok, lastBeat: Date.now(), version: s.version + 1 }));
        } catch {
          setState((s) => ({ ...s, connected: false }));
        }
      }, POLL_MS);
    };

    const connect = () => {
      if (closed) return;
      es = new EventSource(`${API_BASE}/api/stream`);
      es.onopen = () => {
        failures.current = 0;
        setState((s) => ({ ...s, connected: true, mode: "sse" }));
      };
      es.onerror = () => {
        failures.current += 1;
        setState((s) => ({ ...s, connected: false }));
        if (failures.current >= 3) {
          es?.close();
          startPolling();
          window.setTimeout(() => {
            if (poll != null) {
              window.clearInterval(poll);
              poll = null;
            }
            failures.current = 0;
            connect();
          }, 120_000);
        }
      };
      for (const name of EVENTS) {
        es.addEventListener(name, (ev) => {
          let data: Record<string, unknown> = {};
          try {
            data = JSON.parse((ev as MessageEvent).data);
          } catch {
            /* ignore malformed frame */
          }
          const item: StreamEvent = { event: name, data };
          if (name === "signal" && data.verdict === "QUALIFIED") play("chime");
          if (name === "resolution") play(data.state === "TP_HIT" ? "tp" : data.state === "SL_HIT" ? "sl" : "alert");
          setState((s) => ({
            ...s,
            connected: true,
            lastBeat: Date.now(),
            version: name === "heartbeat" || name === "hello" ? s.version : s.version + 1,
            events: name === "heartbeat" ? s.events : [item, ...s.events].slice(0, 50),
          }));
        });
      }
    };
    connect();
    return () => {
      closed = true;
      es?.close();
      if (poll != null) window.clearInterval(poll);
    };
  }, []);
  return state;
}

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

export interface InstallState {
  canPrompt: boolean;
  installed: boolean;
  isIos: boolean;
  promptInstall: () => Promise<"accepted" | "dismissed" | "unavailable">;
}

/** Captures `beforeinstallprompt` so the navbar can offer a real install button. */
export function useInstallPrompt(): InstallState {
  const deferred = useRef<BeforeInstallPromptEvent | null>(null);
  const [canPrompt, setCanPrompt] = useState(false);
  const [installed, setInstalled] = useState(
    typeof window !== "undefined" &&
      (window.matchMedia?.("(display-mode: standalone)").matches || (navigator as unknown as { standalone?: boolean }).standalone === true),
  );
  const isIos = typeof navigator !== "undefined" && /iphone|ipad|ipod/i.test(navigator.userAgent);

  useEffect(() => {
    const onPrompt = (e: Event) => {
      e.preventDefault();
      deferred.current = e as BeforeInstallPromptEvent;
      setCanPrompt(true);
    };
    const onInstalled = () => {
      setInstalled(true);
      setCanPrompt(false);
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  const promptInstall = useCallback(async () => {
    const ev = deferred.current;
    if (!ev) return "unavailable" as const;
    await ev.prompt();
    const choice = await ev.userChoice;
    deferred.current = null;
    setCanPrompt(false);
    if (choice.outcome === "accepted") setInstalled(true);
    return choice.outcome;
  }, []);

  return { canPrompt, installed, isIos, promptInstall };
}
