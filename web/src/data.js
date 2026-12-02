// Data layer: reads the JSON state that GitHub Actions commits to /data.
//
// VITE_DATA_BASE (set at build time) points at the live state, e.g.
//   https://raw.githubusercontent.com/<you>/majorpulse-fx/main/data
// If it is unset or unreachable, the app falls back to the bundled demo seed in
// public/data (clearly labelled DEMO in the UI).
import { useCallback, useEffect, useRef, useState } from "react";

const LIVE_BASE = (import.meta.env.VITE_DATA_BASE || "").replace(/\/$/, "");
const DEMO_BASE = "./data";
const FILES = ["signals", "currency_strength", "validation_metrics", "paper_ledger", "status"];

async function getJSON(base, name) {
  const bust = base.startsWith("http") ? `?t=${Math.floor(Date.now() / 60000)}` : "";
  const r = await fetch(`${base}/${name}.json${bust}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return r.json();
}

async function loadAll(base) {
  const out = {};
  const results = await Promise.allSettled(FILES.map((f) => getJSON(base, f)));
  results.forEach((res, i) => { out[FILES[i]] = res.status === "fulfilled" ? res.value : null; });
  return out;
}

export function useTerminalData(pollMs = 60000) {
  const [state, setState] = useState({ loading: true });
  const baseRef = useRef(LIVE_BASE || DEMO_BASE);

  const refresh = useCallback(async () => {
    let base = LIVE_BASE || DEMO_BASE;
    let data = await loadAll(base);
    let fallback = false;
    if (LIVE_BASE && !data.status && !data.signals) {
      base = DEMO_BASE;
      data = await loadAll(base);
      fallback = true;
    }
    baseRef.current = base;
    const mode = data.signals?.mode || data.status?.mode || (base === DEMO_BASE ? "demo" : "live");
    setState({ loading: false, base, fallback, mode, ...data, fetchedAt: new Date() });
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, pollMs);
    return () => clearInterval(id);
  }, [refresh, pollMs]);

  return { ...state, refresh, candlesUrl: (pair) => `${baseRef.current}/candles/${pair}.json` };
}

// ------------------------------------------------------------------ formatting
export const isJpy = (pair) => pair.endsWith("JPY");
export const fmtPx = (pair, v) => (v == null ? "—" : Number(v).toFixed(isJpy(pair) ? 3 : 5));
export const pct = (v, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
export const fmtR = (v, d = 2) => (v == null ? "—" : `${v >= 0 ? "+" : ""}${Number(v).toFixed(d)}R`);
export const ago = (iso) => {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 90) return `${Math.round(s)}s ago`;
  if (s < 5400) return `${Math.round(s / 60)}m ago`;
  if (s < 172800) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
};

export const SESSIONS = [
  { key: "TOKYO", label: "Tokyo", start: 30, end: 210 },
  { key: "LONDON", label: "London", start: 420, end: 630 },
  { key: "NY", label: "NY Overlap", start: 750, end: 990 },
];

export function sessionNow(d = new Date()) {
  const m = d.getUTCHours() * 60 + d.getUTCMinutes();
  return SESSIONS.find((s) => m >= s.start && m < s.end)?.key || null;
}

export const CURRENCIES = ["USD", "EUR", "GBP", "JPY", "CAD", "AUD", "NZD", "CHF"];
