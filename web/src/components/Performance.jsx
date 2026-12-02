import { useEffect, useRef } from "react";
import { ColorType, LineSeries, createChart } from "lightweight-charts";
import { fmtR, pct, ago } from "../data";

function Kpi({ label, value, sub, tone = "text-white" }) {
  return (
    <div className="rounded-xl border border-line bg-panel p-3.5">
      <div className="text-[10px] uppercase tracking-[0.14em] text-slate-500">{label}</div>
      <div className={`num mt-1 text-2xl font-bold ${tone}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-slate-500">{sub}</div>}
    </div>
  );
}

function Equity({ series }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!ref.current) return;
    const valid = series.filter((s) => s.data?.length);
    if (!valid.length) return;
    const chart = createChart(ref.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#94a3b8", fontSize: 11 },
      grid: { vertLines: { visible: false }, horzLines: { color: "#141c2b" } },
      rightPriceScale: { borderColor: "#1f2a3d" }, timeScale: { borderColor: "#1f2a3d" },
      localization: { priceFormatter: (p) => `${p.toFixed(1)}R` },
    });
    for (const s of valid) {
      const line = chart.addSeries(LineSeries, { color: s.color, lineWidth: 2, priceLineVisible: false, title: s.title });
      const seen = new Set();
      const pts = [];
      for (const p of s.data) {
        let t = Math.floor(new Date(p.t).getTime() / 1000);
        while (seen.has(t)) t += 1;
        seen.add(t);
        pts.push({ time: t, value: p.r });
      }
      line.setData(pts.sort((a, b) => a.time - b.time));
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [series]);
  const empty = !series.some((s) => s.data?.length);
  return (
    <div className="relative h-64">
      <div ref={ref} className="absolute inset-0" />
      {empty && <div className="absolute inset-0 flex items-center justify-center text-sm text-slate-500">No closed trades yet</div>}
    </div>
  );
}

function Pill({ status }) {
  const map = { ACTIVE: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/40", QUARANTINED: "bg-amber-500/15 text-amber-300 ring-amber-500/40" };
  return <span className={`rounded px-1.5 py-0.5 text-[10.5px] font-bold ring-1 ${map[status] || "bg-slate-500/15 text-slate-300 ring-slate-500/30"}`}>{status}</span>;
}

const Check = ({ ok }) => <span className={ok ? "text-emerald-400" : "text-rose-400"}>{ok ? "✓" : "✗"}</span>;

function PooledResearch({ research }) {
  if (!research) return null;
  const rows = Object.entries(research.variants || {});
  const [from, to] = research.period || [];
  const c = (ok) => <Check ok={ok} />;
  return (
    <div>
      <h2 className="mb-2 text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">Pooled research · round 3 (pre-registered, 22 pairs, one rule set)</h2>
      <div className="overflow-x-auto rounded-xl border border-line">
        <table className="w-full min-w-[980px] text-sm">
          <thead className="bg-panel text-left text-[11px] uppercase tracking-wider text-slate-500">
            <tr>
              <th className="px-3 py-2">Variant</th><th className="text-right">Trades</th><th className="text-right">Raw WR</th><th className="text-right">Decided WR</th>
              <th className="text-right">PF</th><th className="text-right">Expectancy</th><th className="text-right">p-value</th><th className="text-right">Worst-year MC p95 DD</th>
              <th className="text-right">G10 PF</th><th className="text-right">Crosses PF</th><th className="text-center">Trades · WR · PF · p</th><th className="px-3">Result</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([id, v]) => (
              <tr key={id} className="border-t border-line">
                <td className="px-3 py-2 text-slate-200"><span className="font-semibold text-white">{id}</span> <span className="text-[11px] text-slate-500">{v.name}</span></td>
                <td className="num text-right">{v.stats?.trades ?? 0}</td>
                <td className="num text-right">{pct(v.stats?.win_rate)}</td>
                <td className="num text-right">{pct(v.stats?.decided_win_rate)}</td>
                <td className="num text-right">{v.stats?.profit_factor ?? "—"}</td>
                <td className={`num text-right ${(v.stats?.expectancy_r ?? 0) >= 0 ? "text-buy" : "text-sell"}`}>{fmtR(v.stats?.expectancy_r, 3)}</td>
                <td className="num text-right">{v.p_value != null ? v.p_value.toFixed(4) : "—"}</td>
                <td className="num text-right">{v.mc_dd_p95_worst != null ? `${v.mc_dd_p95_worst}%` : "—"}</td>
                <td className="num text-right">{v.g10?.profit_factor ?? "—"}</td>
                <td className="num text-right">{v.crosses?.profit_factor ?? "—"}</td>
                <td className="num text-center tracking-[0.4em]">{c(v.checks?.trades)}{c(v.checks?.decided_wr)}{c(v.checks?.pf)}{c(v.checks?.significance)}</td>
                <td className="px-3"><Pill status={v.pass ? "ACTIVE" : "QUARANTINED"} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[11px] text-slate-500">
        Development period {from?.slice(0, 10)} → {to?.slice(0, 10)} (Dukascopy M15 bid, all costs). Each variant uses one fixed rule set on all 22 tradeable pairs; no per-pair tuning or pair selection.
        Gate: ≥200 trades, decided WR ≥ 60%, PF ≥ 1.35 and day-clustered bootstrap p &lt; {research.alpha?.toFixed(5)} (Bonferroni, {research.n_hypotheses} hypotheses). Only variants that pass may open the sealed 12-month holdout (Dec 2025 → now), once.
        T = daily trend + H1 pullback · F = 4pm London fix reversal · SE = local-hours seasonality · D / S1_BREAKOUT / S2_SWEEP = the former live modules re-tested on all pairs.
      </p>
    </div>
  );
}

export default function Performance({ validation, ledger }) {
  const live = ledger?.stats?.overall || {};
  const oosA = validation?.summary?.active_combos || {};
  const oosAll = validation?.summary?.all_combos || {};
  const tiersLive = ledger?.stats?.by_tier || {};
  const tiersOos = validation?.summary?.by_tier || {};
  const combos = validation?.combos || [];

  return (
    <div className="space-y-5">
      <div>
        <h2 className="mb-2 text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">Live paper-traded ledger</h2>
        <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
          <Kpi label="Decided win rate" value={pct(live.decided_win_rate ?? live.win_rate)} sub={`${live.trades || 0} closed · ${live.breakevens || 0} BE excluded · raw ${pct(live.win_rate)}`} tone={(live.decided_win_rate ?? live.win_rate ?? 0) >= 0.6 ? "text-buy" : "text-white"} />
          <Kpi label="Profit factor" value={live.profit_factor ?? "—"} />
          <Kpi label="Expectancy" value={fmtR(live.expectancy_r, 3)} sub="per trade, net of spread" />
          <Kpi label="Net result" value={fmtR(live.total_r, 1)} tone={(live.total_r ?? 0) >= 0 ? "text-buy" : "text-sell"} />
          <Kpi label="Outcomes" value={`${ledger?.stats?.outcomes?.TP_HIT ?? 0}/${ledger?.stats?.outcomes?.SL_HIT ?? 0}/${ledger?.stats?.outcomes?.BE_HIT ?? 0}`} sub="TP / SL / BE" />
        </div>
      </div>

      <div className="rounded-xl border border-line bg-panel p-4">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">Equity curve (cumulative R)</h3>
          <div className="flex gap-3 text-[11px] text-slate-400">
            <span><i className="mr-1 inline-block h-1.5 w-3 rounded bg-emerald-400 align-middle" />Live paper</span>
            <span><i className="mr-1 inline-block h-1.5 w-3 rounded bg-sky-400 align-middle" />Walk-forward OOS (active modules)</span>
          </div>
        </div>
        <Equity series={[
          { title: "Paper", color: "#10B981", data: ledger?.equity_curve || [] },
          { title: "OOS", color: "#38bdf8", data: validation?.equity_curve_oos_active || [] },
        ]} />
      </div>

      <div className="grid gap-3 md:grid-cols-3">
        <div className="rounded-xl border border-line bg-panel p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">Walk-forward OOS</h3>
          <dl className="space-y-1.5 text-sm">
            <div className="flex justify-between"><dt className="text-slate-400">Active modules</dt><dd className="num">{pct(oosA.win_rate)} WR · PF {oosA.profit_factor ?? "—"} · {oosA.trades ?? 0} tr</dd></div>
            <div className="flex justify-between"><dt className="text-slate-400">All modules</dt><dd className="num">{pct(oosAll.win_rate)} WR · PF {oosAll.profit_factor ?? "—"} · {oosAll.trades ?? 0} tr</dd></div>
            <div className="flex justify-between"><dt className="text-slate-400">Modules live / quarantined</dt><dd className="num">{validation?.summary?.n_active ?? 0} / {validation?.summary?.n_quarantined ?? 0}</dd></div>
            <div className="flex justify-between"><dt className="text-slate-400">Last validation</dt><dd>{ago(validation?.generated_at)}</dd></div>
          </dl>
        </div>
        {["1:0.8-1.5", "1:1.5-2.0"].map((t) => (
          <div key={t} className="rounded-xl border border-line bg-panel p-4">
            <h3 className="mb-3 text-sm font-semibold text-white">Tier {t}</h3>
            <dl className="space-y-1.5 text-sm">
              <div className="flex justify-between"><dt className="text-slate-400">Live paper</dt><dd className="num">{pct(tiersLive[t]?.win_rate)} · {tiersLive[t]?.trades ?? 0} tr · {fmtR(tiersLive[t]?.expectancy_r)}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-400">Walk-forward OOS</dt><dd className="num">{pct(tiersOos[t]?.win_rate)} · {tiersOos[t]?.trades ?? 0} tr · {fmtR(tiersOos[t]?.expectancy_r)}</dd></div>
            </dl>
          </div>
        ))}
      </div>

      <div>
        <h2 className="mb-2 text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">4-gate validation · per module</h2>
        <div className="overflow-x-auto rounded-xl border border-line">
          <table className="w-full min-w-[900px] text-sm">
            <thead className="bg-panel text-left text-[11px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-3 py-2">Pair</th><th>Strategy</th><th>Status</th><th className="text-right">OOS trades</th><th className="text-right">Decided WR</th>
                <th className="text-right">PF</th><th className="text-right">MC p95 DD</th><th className="text-center">WF · MC · WR/PF · Live · Pooled</th><th className="px-3">Notes</th>
              </tr>
            </thead>
            <tbody>
              {combos.map((c) => (
                <tr key={`${c.pair}${c.strategy}`} className="border-t border-line">
                  <td className="px-3 py-2 font-semibold text-white">{c.symbol}</td>
                  <td className="text-slate-300">{c.strategy_name} <span className="text-[10px] text-slate-500">{c.timeframe || "M15"}</span></td>
                  <td><Pill status={c.status} /></td>
                  <td className="num text-right">{c.oos?.trades ?? 0}</td>
                  <td className={`num text-right ${(c.oos?.decided_win_rate ?? c.oos?.win_rate ?? 0) >= 0.6 ? "text-buy" : "text-slate-300"}`} title={`raw WR ${pct(c.oos?.win_rate)}`}>{pct(c.oos?.decided_win_rate ?? c.oos?.win_rate)}</td>
                  <td className="num text-right">{c.oos?.profit_factor ?? "—"}</td>
                  <td className="num text-right">{c.monte_carlo?.dd_p95 != null ? `${c.monte_carlo.dd_p95}%` : "—"}</td>
                  <td className="num text-center tracking-[0.4em]"><Check ok={c.gates?.walk_forward} /><Check ok={c.gates?.monte_carlo} /><Check ok={c.gates?.win_rate_pf} /><Check ok={c.gates?.live_paper} /><Check ok={c.gates?.pooled !== false} /></td>
                  <td className="max-w-[340px] truncate px-3 text-[11px] text-slate-500" title={(c.reasons || []).join("; ")}>
                    {c.tokyo_enabled ? "Tokyo enabled. " : ""}{(c.reasons || []).join("; ") || "All gates passed"}{c.is_stats ? ` · IS: ${c.is_stats.trades} tr, ${pct(c.is_stats.decided_win_rate)} dWR, PF ${c.is_stats.profit_factor ?? "—"}` : ""}
                  </td>
                </tr>
              ))}
              {!combos.length && <tr><td colSpan={9} className="px-3 py-6 text-center text-slate-500">No validation run yet. Trigger “Nightly Validation” in GitHub Actions.</td></tr>}
            </tbody>
          </table>
        </div>
        {validation?.protocol && (
          <p className="mt-2 text-[11px] text-slate-500">
            H1 modules: 730 days, 70% in-sample / 30% out-of-sample · gate ≥15 OOS trades, decided WR ≥ 60% (breakevens excluded), PF ≥ 1.35, MC p95 DD ≤ 8.5%. M15 module D: {validation.protocol.train_months}m train / {validation.protocol.test_months}m out-of-sample, stepped {validation.protocol.step_months}m · {validation.protocol.mc_runs} Monte Carlo shuffles (p95 DD ≤ {validation.protocol.mc_dd_limit_pct}% at 1% risk) · gate WR ≥ {validation.protocol.min_win_rate * 100}% & PF ≥ {validation.protocol.min_profit_factor} with ≥ {validation.protocol.min_oos_trades} OOS trades. {(validation.protocol.notes || []).join(" ")}
          </p>
        )}
      </div>

      <PooledResearch research={validation?.pooled_research} />
    </div>
  );
}
