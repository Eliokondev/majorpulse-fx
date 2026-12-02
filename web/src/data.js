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

// ------------------------------------------------------------------ live via Supabase connector
// Claude artifacts cannot fetch other sites, so the artifact build (VITE_SUPABASE_PROJECT set) reads the
// same JSON state from a Supabase table through the viewer's Supabase connector (claude.use("mcp")).
// A pg_cron job inside Supabase copies it from the GitHub repo every 2 minutes.
const SB_PROJECT = import.meta.env.VITE_SUPABASE_PROJECT || "";
const SB_SERVER = "Supabase";
const CORE = ["signals", "currency_strength", "paper_ledger", "status"];

function parseRows(payload) {
  // execute_sql answers {result: "...<untrusted-data-x>[rows]</untrusted-data-x>..."} or the rows directly.
  if (Array.isArray(payload)) return payload;
  const text = typeof payload === "string" ? payload : payload && typeof payload.result === "string" ? payload.result : null;
  if (!text) return [];
  const m = text.match(/<untrusted-data-[^>]+>\s*([\s\S]*?)\s*<\/untrusted-data-/);
  try { return JSON.parse(m ? m[1] : text); } catch { return []; }
}

async function sbQuery(mcp, names) {
  const list = names.map((n) => `'${n.replace(/[^A-Za-z0-9_/]/g, "")}'`).join(",");
  const query = `select name, body, fetched_at from majorpulse.state where name in (${list})`;
  const res = await mcp.callTool(SB_SERVER, "execute_sql", { project_id: SB_PROJECT, query }, { cache: false });
  const out = {};
  let fetched = null;
  for (const r of parseRows(res.payload)) {
    out[r.name] = typeof r.body === "string" ? JSON.parse(r.body) : r.body;
    if (!fetched || r.fetched_at > fetched) fetched = r.fetched_at;
  }
  return { data: out, fetched };
}

let mcpPromise = null;
function getMcp() {
  if (!SB_PROJECT || typeof window === "undefined" || !window.claude?.use) return Promise.resolve(null);
  if (!mcpPromise) mcpPromise = window.claude.use("mcp").catch(() => null);
  return mcpPromise;
}

const LIVE_HELP = {
  needs_reauth: "Reconnect Supabase in claude.ai Settings → Connectors to see live signals.",
  server_not_connected: "Add the Supabase connector in claude.ai Settings → Connectors to see live signals.",
  selection_required: "Choose which Supabase connection to use when claude.ai asks, to see live signals.",
  not_in_manifest: "Live data is turned off for this page. Allow Supabase for it to see live signals.",
  approval_required: "Live data needs your approval to read from Supabase.",
  blocked_by_policy: "Your organisation's policy blocks the Supabase connector here.",
};

export function useTerminalData(pollMs = 60000) {
  const [state, setState] = useState({ loading: true });
  const baseRef = useRef(LIVE_BASE || DEMO_BASE);
  const mcpRef = useRef(null);
  const valAt = useRef(0);

  const loadFiles = useCallback(async () => {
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
    setState((prev) => (prev.source === "supabase" ? prev : { ...prev, loading: false, base, fallback, mode, ...data,
      source: SB_PROJECT ? "snapshot" : "files", fetchedAt: new Date() }));
  }, []);

  const refresh = useCallback(async (userGesture = false) => {
    const mcp = await getMcp();
    mcpRef.current = mcp;
    if (mcp) {
      try {
        const wantVal = userGesture || Date.now() - valAt.current > 15 * 60000;
        const { data, fetched } = await sbQuery(mcp, wantVal ? [...CORE, "validation_metrics"] : CORE);
        if (wantVal && data.validation_metrics) valAt.current = Date.now();
        if (data.status || data.signals) {
          setState((prev) => ({ ...prev, loading: false, base: "supabase", fallback: false, liveError: null,
            mode: data.signals?.mode || "live", ...data, source: "supabase", syncedAt: fetched, fetchedAt: new Date() }));
          return;
        }
      } catch (err) {
        const code = err?.code || "upstream_error";
        const help = LIVE_HELP[code] || "Live data is temporarily unavailable; retrying every minute.";
        setState((prev) => ({ ...prev, liveError: { code, help } }));   // last-good live data stays (see below)
      }
    }
    if (!mcp && SB_PROJECT) {
      setState((prev) => ({ ...prev, liveError: { code: "unavailable",
        help: "Live data works when this page is open in Claude with your Supabase connector." } }));
    }
    await loadFiles();
  }, [loadFiles]);

  useEffect(() => {
    if (SB_PROJECT) loadFiles();      // paint the bundled snapshot at once, then upgrade to live
    refresh();
    const id = setInterval(() => refresh(false), pollMs);
    return () => clearInterval(id);
  }, [refresh, pollMs]);

  const loadCandles = useCallback(async (name) => {
    const mcp = mcpRef.current;
    if (mcp) {
      try {
        const { data } = await sbQuery(mcp, [`candles/${name}`]);
        if (data[`candles/${name}`]) return data[`candles/${name}`];
      } catch { /* fall back to bundled file */ }
    }
    const r = await fetch(`${baseRef.current}/candles/${name}.json`, { cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  }, []);

  return { ...state, refresh, loadCandles, candlesUrl: (pair) => `${baseRef.current}/candles/${pair}.json` };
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
