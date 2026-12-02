import { useMemo, useState } from "react";
import { fmtPx, fmtR, ago } from "../data";

const TABS = [
  { key: "all", label: "All Pairs (10)" },
  { key: "major", label: "USD Majors (7)" },
  { key: "cross", label: "Crosses (3)" },
  { key: "runway", label: "1:1.5–1:2.0 High-Runway" },
  { key: "active", label: "Active Only" },
];

const STRAT_BADGE = {
  A: "bg-violet-500/15 text-violet-300 ring-violet-500/30",
  B: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
  C: "bg-teal-500/15 text-teal-300 ring-teal-500/30",
  D: "bg-amber-500/15 text-amber-200 ring-amber-500/30",
  S1_BREAKOUT: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
  S2_SWEEP: "bg-violet-500/15 text-violet-300 ring-violet-500/30",
  S3_REVERSION: "bg-teal-500/15 text-teal-300 ring-teal-500/30",
};
const rrOf = (s) => Number(s.rr ?? String(s.tier || "1:0").split(":")[1]);
const stratLabel = (s) => (s.strategy?.startsWith("S") ? s.strategy.split("_")[0] : s.strategy);

function Tier({ tier, rr }) {
  const hi = rr >= 1.5;
  return (
    <span className={`rounded-md px-2 py-0.5 text-xs font-bold ring-1 ${hi ? "bg-emerald-400/15 text-emerald-300 ring-emerald-400/50" : "bg-slate-400/10 text-slate-200 ring-slate-400/30"}`}>
      {tier}{hi ? " HIGH-RUNWAY" : ""}
    </span>
  );
}

function Level({ label, value, sub, tone }) {
  return (
    <div className="rounded-lg bg-ink/60 px-2.5 py-2 ring-1 ring-line">
      <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`num text-[15px] font-semibold ${tone}`}>{value}</div>
      {sub && <div className="num text-[11px] text-slate-500">{sub}</div>}
    </div>
  );
}

export function SignalCard({ s, onOpen }) {
  const [copied, setCopied] = useState(false);
  const buy = s.direction > 0;
  const accent = buy ? "text-buy" : "text-sell";
  const floatingR = s.floating_r;
  const pending = s.status === "PENDING";
  const copy = (e) => {
    e.stopPropagation();
    const txt = `${s.symbol} ${s.side} ${s.entry_type === "LIMIT" ? "LIMIT" : "MARKET"} @ ${fmtPx(s.pair, s.entry)} | SL ${fmtPx(s.pair, s.sl)} (${s.sl_pips}p) | TP ${fmtPx(s.pair, s.tp)} (${s.tp_pips}p) | R:R ${s.tier} | Size ${s.size || "1.0R"}${s.breakeven_at_1r ? " | Move SL to BE at +1R" : ""}`;
    navigator.clipboard?.writeText(txt).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); });
  };
  return (
    <article onClick={() => onOpen(s)} className={`group cursor-pointer rounded-xl border bg-panel p-4 transition hover:-translate-y-0.5 hover:bg-panel2 ${buy ? "border-emerald-500/25 hover:border-emerald-500/50" : "border-rose-500/25 hover:border-rose-500/50"}`}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-xl font-bold tracking-tight text-white">{s.symbol}</h3>
            <span className="rounded bg-slate-700/50 px-1.5 py-0.5 text-[10px] font-semibold tracking-wider text-slate-300">{s.category}</span>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <span className={`rounded-md px-2 py-0.5 text-xs font-black tracking-wider ${buy ? "bg-buy text-ink" : "bg-sell text-white"}`}>{s.side}</span>
            <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ${STRAT_BADGE[s.strategy] || STRAT_BADGE.D}`}>{stratLabel(s)} · {s.strategy_name}</span>
            <Tier tier={s.tier} rr={rrOf(s)} />
            <span className="rounded bg-slate-700/40 px-1.5 py-0.5 text-[10px] font-semibold text-slate-400">{s.timeframe || (s.bar_minutes === 60 ? "H1" : "M15")}</span>
          </div>
        </div>
        <div className="text-right">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">{s.override ? "OOS win rate (below gate)" : "Verified OOS win rate"}</div>
          <div className="num text-2xl font-bold text-white">{s.confidence != null ? `${s.confidence.toFixed(0)}%` : "—"}</div>
          <div className="text-[10px] text-slate-500">{s.validated_trades ? `${s.validated_trades} OOS trades · PF ${s.validated_pf}` : ""}</div>
        </div>
      </div>

      {s.override && (
        <div className="mt-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] leading-snug text-amber-200">
          <b>BELOW VALIDATION GATES · OWNER OVERRIDE.</b> {s.override_note}
        </div>
      )}
      <p className="mt-2 text-[12px] text-slate-400">🎯 {s.barrier_label}</p>

      <div className="mt-3 grid grid-cols-3 gap-2">
        <Level label={s.entry_type === "LIMIT" ? "Limit entry" : "Entry"} value={fmtPx(s.pair, s.entry)} tone="text-white" sub={pending ? "awaiting fill" : s.fill_time ? `filled ${ago(s.fill_time)}` : ""} />
        <Level label="Stop loss" value={fmtPx(s.pair, s.be_moved ? s.entry : s.sl)} tone="text-sell" sub={s.be_moved ? "moved to BE" : `−${s.sl_pips} pips`} />
        <Level label="Take profit" value={fmtPx(s.pair, s.tp)} tone="text-buy" sub={`+${s.tp_pips} pips`} />
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {(s.tags || []).map((t) => <span key={t} className="rounded bg-ink/70 px-1.5 py-0.5 text-[10.5px] text-slate-400 ring-1 ring-line">{t}</span>)}
        <span className={`rounded px-1.5 py-0.5 text-[10.5px] font-semibold ring-1 ${String(s.size).startsWith("0.5") ? "bg-amber-500/10 text-amber-300 ring-amber-500/30" : "bg-ink/70 text-slate-300 ring-line"}`}>{s.size || "1.0R"}</span>
        {s.breakeven_at_1r && <span className={`rounded px-1.5 py-0.5 text-[10.5px] ring-1 ${s.be_moved ? "bg-emerald-500/25 font-semibold text-emerald-200 ring-emerald-400/60" : "bg-emerald-500/10 text-emerald-300 ring-emerald-500/30"}`}>{s.be_moved ? "● BREAKEVEN ACTIVE" : "BE @ +1R"}</span>}
      </div>

      <div className="mt-3 flex items-center justify-between border-t border-line pt-3">
        <div className="text-xs">
          <span className="text-slate-500">Floating </span>
          {pending ? <span className="text-slate-400">— pending limit</span> : (
            <span className={`num font-semibold ${(floatingR ?? 0) >= 0 ? "text-buy" : "text-sell"}`}>
              {s.floating_pips != null ? `${s.floating_pips > 0 ? "+" : ""}${s.floating_pips}p · ` : ""}{fmtR(floatingR)}
            </span>
          )}
          <span className="ml-2 text-slate-600">{s.session} · {ago(s.signal_time)}</span>
        </div>
        <button onClick={copy} className={`rounded-md px-2.5 py-1 text-xs font-semibold ring-1 transition ${copied ? "bg-emerald-500/20 text-emerald-300 ring-emerald-500/40" : `bg-ink ${accent} ring-line hover:ring-slate-500`}`}>
          {copied ? "Copied ✓" : "Copy trade"}
        </button>
      </div>
    </article>
  );
}

function Radar({ scanned, activeCombos, totalCombos, validationAt, overrides }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line bg-panel/40 px-6 py-14 text-center">
      <svg width="120" height="120" viewBox="0 0 120 120" aria-hidden>
        {[56, 40, 24].map((r) => <circle key={r} cx="60" cy="60" r={r} fill="none" stroke="#1f2a3d" />)}
        <line x1="4" y1="60" x2="116" y2="60" stroke="#1f2a3d" /><line x1="60" y1="4" x2="60" y2="116" stroke="#1f2a3d" />
        <g className="radar-sweep"><path d="M60 60 L60 4 A56 56 0 0 1 108 32 Z" fill="url(#g)" /></g>
        <defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stopColor="#10B981" stopOpacity="0.45" /><stop offset="1" stopColor="#10B981" stopOpacity="0" /></linearGradient></defs>
        <circle cx="60" cy="60" r="3" fill="#10B981" />
      </svg>
      <h3 className="mt-4 text-lg font-semibold text-white">Scanning 10 G10 Pairs</h3>
      <p className="mt-1 max-w-md text-sm text-slate-400">Waiting for A+ liquidity, structural runway & regime confluence. The engine never forces a low-probability trade.</p>
      <p className="mt-3 text-xs text-slate-500">
        {validationAt
          ? <>{activeCombos} of {totalCombos} strategy-pair modules currently pass validation{activeCombos === 0 ? ": every module is quarantined, either by its own out-of-sample gates or by the pooled 22-pair test (see Performance → Pooled research). The board stays empty rather than publish an unproven edge." : "."}</>
          : "Awaiting the first nightly walk-forward validation run — no module may publish until it passes."}
      </p>
      {overrides?.length ? <p className="mt-2 max-w-lg text-xs text-amber-300/80">Also scanning by owner override (below gates): {overrides.map((o) => o.combo.replace(":", " · ")).join(", ")}</p> : null}
      {scanned?.length ? <p className="mt-1 text-[11px] text-slate-600">{scanned.length} modules scanned this cycle</p> : null}
    </div>
  );
}

export default function SignalBoard({ signals, recent, status, scanned, onOpen }) {
  const [tab, setTab] = useState("all");
  const list = useMemo(() => {
    const all = signals || [];
    switch (tab) {
      case "major": return all.filter((s) => s.category === "MAJOR");
      case "cross": return all.filter((s) => s.category === "CROSS");
      case "runway": return all.filter((s) => rrOf(s) >= 1.5);
      case "active": return all.filter((s) => s.status === "ACTIVE");
      default: return all;
    }
  }, [signals, tab]);

  return (
    <section>
      <div className="mb-3 flex flex-wrap items-center gap-1.5">
        {TABS.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)} className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${tab === t.key ? "bg-white text-ink" : "bg-panel text-slate-400 ring-1 ring-line hover:text-slate-200"}`}>
            {t.label}
          </button>
        ))}
        <span className="ml-auto text-xs text-slate-500">{(signals || []).length} open · {(signals || []).filter((s) => s.status === "PENDING").length} pending limits</span>
      </div>
      {list.length ? (
        <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
          {list.map((s) => <SignalCard key={s.id} s={s} onOpen={onOpen} />)}
        </div>
      ) : (
        <Radar scanned={scanned} activeCombos={status?.active_combos ?? 0} totalCombos={status?.total_combos ?? 18} validationAt={status?.validation_generated_at} overrides={status?.override_combos} />
      )}

      {recent?.length ? (
        <div className="mt-6">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">Recently closed</h3>
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-sm">
              <thead className="bg-panel text-left text-[11px] uppercase tracking-wider text-slate-500">
                <tr><th className="px-3 py-2">Pair</th><th>Side</th><th>Strategy</th><th>Tier</th><th>Outcome</th><th className="text-right">Result</th><th className="px-3 text-right">Closed</th></tr>
              </thead>
              <tbody>
                {recent.slice(0, 12).map((s) => (
                  <tr key={s.id} onClick={() => onOpen(s)} className="cursor-pointer border-t border-line hover:bg-panel/60">
                    <td className="px-3 py-2 font-semibold text-white">{s.symbol}</td>
                    <td className={s.direction > 0 ? "text-buy" : "text-sell"}>{s.side}</td>
                    <td className="text-slate-400">{stratLabel(s)}</td>
                    <td className="text-slate-300">{s.tier}</td>
                    <td><span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${s.status === "TP_HIT" ? "bg-emerald-500/15 text-emerald-300" : s.status === "SL_HIT" ? "bg-rose-500/15 text-rose-300" : "bg-slate-500/15 text-slate-300"}`}>{s.status}</span></td>
                    <td className={`num text-right ${(s.r ?? 0) >= 0 ? "text-buy" : "text-sell"}`}>{fmtR(s.r)}</td>
                    <td className="px-3 text-right text-slate-500">{ago(s.exit_time)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </section>
  );
}
