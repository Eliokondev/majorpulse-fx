import { useCallback, useEffect, useRef, useState } from "react";
import { useTerminalData } from "./data";
import StatusBar from "./components/StatusBar";
import StrengthStrip from "./components/StrengthStrip";
import SignalBoard from "./components/SignalBoard";
import ChartDrawer from "./components/ChartDrawer";
import Performance from "./components/Performance";

function chime() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [880, 1320].forEach((f, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = f; o.type = "sine";
      g.gain.setValueAtTime(0.0001, ctx.currentTime + i * 0.16);
      g.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + i * 0.16 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.16 + 0.35);
      o.connect(g).connect(ctx.destination); o.start(ctx.currentTime + i * 0.16); o.stop(ctx.currentTime + i * 0.16 + 0.4);
    });
  } catch { /* audio unavailable */ }
}

function readAlertsPref() {
  try { return localStorage.getItem("mp-alerts") === "1"; } catch { return false; }
}

export default function App() {
  const d = useTerminalData(60000);
  const [view, setView] = useState("signals");
  const [open, setOpen] = useState(null);
  const [alertsOn, setAlertsOn] = useState(readAlertsPref);
  const seen = useRef(null);

  const toggleAlerts = useCallback(async () => {
    const next = !alertsOn;
    if (next && "Notification" in window && Notification.permission === "default") {
      try { await Notification.requestPermission(); } catch { /* ignore */ }
    }
    if (next) chime();
    setAlertsOn(next);
    try { localStorage.setItem("mp-alerts", next ? "1" : "0"); } catch { /* ignore */ }
  }, [alertsOn]);

  useEffect(() => {
    const sigs = d.signals?.signals || [];
    const ids = new Set(sigs.map((s) => s.id));
    if (seen.current && alertsOn) {
      const fresh = sigs.filter((s) => !seen.current.has(s.id) && (s.confidence ?? 0) >= 60);
      if (fresh.length) {
        chime();
        if ("Notification" in window && Notification.permission === "granted") {
          fresh.forEach((s) => new Notification(`${s.symbol} ${s.side} · ${s.tier}`, {
            body: `${s.strategy_name} · entry ${s.entry} · SL ${s.sl_pips}p · TP ${s.tp_pips}p · ${s.confidence}% validated`,
            tag: s.id,
          }));
        }
      }
    }
    seen.current = ids;
  }, [d.signals, alertsOn]);

  if (d.loading) {
    return <div className="flex h-screen items-center justify-center text-slate-500">Connecting to MajorPulse state…</div>;
  }

  const demo = d.mode !== "live";
  return (
    <div className="min-h-screen">
      <StatusBar status={d.status} strength={d.currency_strength} mode={d.mode} alertsOn={alertsOn} onToggleAlerts={toggleAlerts} />
      {demo && (
        <div className="border-b border-amber-500/30 bg-amber-500/10 px-4 py-2 text-center text-xs text-amber-200">
          <b>DEMO DATA</b> — illustrative seed so the terminal renders before the engine's first run. These signals and statistics are <b>not real</b>.
          {d.fallback ? " (Live state unreachable — check VITE_DATA_BASE and that the repo is public.)" : ""}
        </div>
      )}
      {d.source === "supabase" && (
        <div className="border-b border-emerald-500/20 bg-emerald-500/5 px-4 py-1.5 text-center text-[11px] text-emerald-300/90">
          Live via your Supabase connector · synced from the engine {d.syncedAt ? new Date(d.syncedAt).toISOString().slice(11, 16) + " UTC" : ""} · refreshes every minute
        </div>
      )}
      {d.source === "snapshot" && (
        <div className="flex flex-wrap items-center justify-center gap-3 border-b border-amber-500/30 bg-amber-500/10 px-4 py-2 text-center text-xs text-amber-200">
          <span><b>SNAPSHOT</b> from the last publish, not live. {d.liveError?.help || "Connecting to live data…"}</span>
          {d.liveError && <button onClick={() => d.refresh(true)} className="rounded-md bg-amber-400/20 px-2.5 py-1 font-semibold text-amber-100 ring-1 ring-amber-400/40 hover:bg-amber-400/30">{d.liveError.code === "approval_required" ? "Allow live data" : "Try again"}</button>}
        </div>
      )}
      {d.source === "supabase" && d.liveError && (
        <div className="flex items-center justify-center gap-3 border-b border-amber-500/30 bg-amber-500/10 px-4 py-1.5 text-xs text-amber-200">
          <span>Live refresh failed: {d.liveError.help} Showing the last live data.</span>
          <button onClick={() => d.refresh(true)} className="rounded-md bg-amber-400/20 px-2 py-0.5 font-semibold ring-1 ring-amber-400/40">Retry</button>
        </div>
      )}
      <main className="mx-auto max-w-[1500px] space-y-4 px-4 py-4">
        <StrengthStrip strength={d.currency_strength} />
        <nav className="flex gap-1 border-b border-line">
          {[["signals", "Signal Board"], ["performance", "Verified Performance & Validation"]].map(([k, l]) => (
            <button key={k} onClick={() => setView(k)} className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${view === k ? "border-emerald-400 text-white" : "border-transparent text-slate-500 hover:text-slate-300"}`}>{l}</button>
          ))}
        </nav>
        {view === "signals" ? (
          <SignalBoard signals={d.signals?.signals} recent={d.signals?.recent} status={d.status} scanned={d.signals?.scanned} onOpen={setOpen} />
        ) : (
          <Performance validation={d.validation_metrics} ledger={d.paper_ledger} />
        )}
        <footer className="pt-6 pb-10 text-center text-[11px] leading-relaxed text-slate-600">
          Signals are generated automatically by a rules-based engine and paper-traded for transparency. Past and simulated performance does not guarantee future results. Not financial advice — trade at your own risk.
          {d.status?.errors?.length ? <div className="mt-1 text-amber-500/70">Feed warnings: {d.status.errors.slice(0, 3).join(" · ")}</div> : null}
        </footer>
      </main>
      {open && <ChartDrawer signal={open} loadCandles={d.loadCandles} onClose={() => setOpen(null)} />}
    </div>
  );
}
