import { useEffect, useState } from "react";
import { SESSIONS, ago, sessionNow } from "../data";

function useNow(ms = 1000) {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const id = setInterval(() => setNow(new Date()), ms); return () => clearInterval(id); }, [ms]);
  return now;
}

function countdown(ms) {
  if (ms <= 0) return "now";
  const s = Math.floor(ms / 1000);
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${String(m).padStart(2, "0")}m`;
  return `${m}m ${String(sec).padStart(2, "0")}s`;
}

const BIAS = {
  BULLISH: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/40",
  BEARISH: "bg-rose-500/15 text-rose-300 ring-rose-500/40",
  NEUTRAL: "bg-slate-500/15 text-slate-300 ring-slate-500/40",
};

export default function StatusBar({ status, strength, mode, alertsOn, onToggleAlerts }) {
  const now = useNow();
  const active = sessionNow(now);
  const utcMin = now.getUTCHours() * 60 + now.getUTCMinutes();
  const h1Active = now.getUTCDay() >= 1 && now.getUTCDay() <= 5 && utcMin >= 420 && utcMin <= 1020;
  const events = status?.news?.upcoming || [];
  const next = events.find((e) => new Date(e.time).getTime() + 15 * 60000 > now.getTime());
  const nextMs = next ? new Date(next.time).getTime() - now.getTime() : null;
  const blackout = next && nextMs <= 30 * 60000 && nextMs >= -15 * 60000;
  const dxy = strength?.dxy;
  const newsDown = status && status.news && status.news.ok === false;

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-ink/95 backdrop-blur">
      <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5 text-sm">
        <div className="flex items-center gap-2.5">
          <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden><rect width="32" height="32" rx="7" fill="#111827" /><path d="M4 18h6l3-9 5 15 3-8h7" stroke="#10B981" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
          <div className="leading-tight">
            <div className="font-semibold tracking-tight text-white">MajorPulse <span className="text-emerald-400">FX</span></div>
            <div className="text-[10px] uppercase tracking-[0.18em] text-slate-500">G10 Signal Terminal</div>
          </div>
          <span className={`ml-1 rounded px-1.5 py-0.5 text-[10px] font-bold tracking-wider ${mode === "live" ? "bg-emerald-500/15 text-emerald-300" : "bg-amber-500/20 text-amber-300"}`}>
            {mode === "live" ? "LIVE" : "DEMO"}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span className="num text-base font-medium text-white">{now.toISOString().slice(11, 19)}</span>
          <span className="text-xs text-slate-500">UTC</span>
          <div className="ml-1 flex gap-1">
            {SESSIONS.map((s) => (
              <span key={s.key} className={`rounded px-2 py-0.5 text-[11px] font-medium ${active === s.key ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40" : "bg-panel text-slate-500"}`}>
                {active === s.key && <span className="live-dot mr-1 inline-block h-1.5 w-1.5 rounded-full bg-emerald-400 align-middle" />}
                {s.label}
              </span>
            ))}
          </div>
        </div>

        <span className={`rounded px-2 py-0.5 text-[11px] font-semibold ring-1 ${h1Active ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/40" : "bg-panel text-slate-500 ring-line"}`} title="H1 signals are evaluated on candles closing 07:00–17:00 UTC">
          H1 window 07–17 {h1Active ? "· OPEN" : "· CLOSED"}
        </span>

        <div className="flex items-center gap-2">
          <span className="text-xs text-slate-500">DXY</span>
          <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${BIAS[dxy?.bias] || BIAS.NEUTRAL}`}>
            {dxy?.bias || "—"} {dxy?.last ? <span className="num ml-1 font-normal opacity-80">{dxy.last.toFixed(2)}</span> : null}
          </span>
        </div>

        <div className="flex items-center gap-2" title={next ? `${next.currency} ${next.title}` : ""}>
          <span className="text-xs text-slate-500">News</span>
          {newsDown ? (
            <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-semibold text-amber-300 ring-1 ring-amber-500/40">FEED DOWN · BLOCKING</span>
          ) : next ? (
            <span className={`rounded-full px-2.5 py-0.5 text-xs ring-1 ${blackout ? "bg-amber-500/20 text-amber-200 ring-amber-500/50" : "bg-panel text-slate-300 ring-line"}`}>
              {blackout ? "⛔ BLACKOUT · " : ""}<b className="text-amber-300">{next.currency}</b> {next.title.slice(0, 28)} · <span className="num">{countdown(nextMs)}</span>
            </span>
          ) : (
            <span className="rounded-full bg-panel px-2.5 py-0.5 text-xs text-slate-400 ring-1 ring-line">No red-folder events</span>
          )}
        </div>

        <div className="ml-auto flex items-center gap-3">
          <span className="text-xs text-slate-500">Last scan <span className="text-slate-300">{ago(status?.last_scan)}</span></span>
          <button onClick={onToggleAlerts} className={`rounded-md px-2.5 py-1 text-xs font-medium ring-1 transition ${alertsOn ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/40" : "bg-panel text-slate-400 ring-line hover:text-slate-200"}`}>
            {alertsOn ? "🔔 Alerts on" : "🔕 Alerts off"}
          </button>
        </div>
      </div>
    </header>
  );
}
