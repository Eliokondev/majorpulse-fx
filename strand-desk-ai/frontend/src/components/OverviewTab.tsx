import { useMemo } from "react";
import { useApi, fmtPct, fmtR, fmtPrice, ago } from "../utils/api";
import type { ActiveSignalsResponse, HealthResponse, PerformanceResponse, ScannerResponse, Signal } from "../types/api";
import { Badge, Card, EChart, Empty, ErrorNote, Kpi, NoTradeBanner, TIER_COLORS, axisStyle, chartBase, verdictTone } from "./ui";

const REGIME_COLOR: Record<string, string> = {
  STRONG_TREND_BULL: "text-emerald-400 border-emerald-500/40",
  STRONG_TREND_BEAR: "text-crimson-400 border-crimson-500/40",
  RANGE_BOUND: "text-sky-300 border-sky-500/40",
  VOLATILITY_COMPRESSION: "text-violet-300 border-violet-500/40",
  DISORDERLY_SHOCK: "text-amber-400 border-amber-500/40",
};

export function SignalRow({ s, onClick }: { s: Signal; onClick?: () => void }) {
  return (
    <button onClick={onClick} className="grid w-full grid-cols-[1fr_auto] gap-2 rounded border border-line bg-panel2 px-3 py-2 text-left hover:border-slate-600">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={verdictTone(s.verdict)}>{s.verdict}</Badge>
        <span className={`font-mono text-sm font-semibold ${s.direction === "LONG" ? "text-emerald-400" : "text-crimson-400"}`}>{s.direction}</span>
        <span className="font-mono text-sm text-slate-100">{s.display}</span>
        <Badge tone="info">{s.tier}</Badge>
        <span className="text-xs text-muted">{s.family_name}</span>
      </div>
      <div className="text-right font-mono text-xs tabular-nums text-muted">
        p {s.probability == null ? "—" : s.probability.toFixed(3)} · {fmtR(s.expectancy_r, 2)} · {ago(s.created_ts)}
      </div>
      <div className="col-span-2 font-mono text-[11px] tabular-nums text-muted">
        entry <span className="text-slate-200">{fmtPrice(s.entry)}</span> · stop <span className="text-crimson-400">{fmtPrice(s.stop)}</span> · target <span className="text-emerald-400">{fmtPrice(s.target)}</span>
      </div>
    </button>
  );
}

export function OverviewTab({ version, onOpenSignal }: { version: number; onOpenSignal: (id: string) => void }) {
  const health = useApi<HealthResponse>("/api/health", version);
  const active = useApi<ActiveSignalsResponse>("/api/signals/active", version);
  const perf = useApi<PerformanceResponse>("/api/analytics/performance", version);
  const scan = useApi<ScannerResponse>("/api/scanner", version);

  const regimes = useMemo(() => {
    const m: Record<string, string[]> = {};
    for (const r of scan.data?.rows ?? []) if (r.regime) (m[r.regime] ??= []).push(r.display);
    return m;
  }, [scan.data]);

  const equityOption = useMemo(() => {
    const eq = perf.data?.equity ?? {};
    return {
      ...chartBase,
      xAxis: { type: "time", ...axisStyle },
      yAxis: { type: "value", name: "cum R", ...axisStyle },
      series: Object.entries(eq).map(([tier, pts]) => ({
        name: `${tier} OOS`, type: "line", showSymbol: false, smooth: false,
        lineStyle: { width: 1.6, color: TIER_COLORS[tier] }, itemStyle: { color: TIER_COLORS[tier] },
        data: pts.map((p) => [p.ts, Number(p.cum_r.toFixed(3))]),
      })),
    };
  }, [perf.data]);

  const h = health.data;
  const fresh = h?.feeds.filter((f) => f.status === "FRESH").length ?? 0;
  const stale = h?.feeds.filter((f) => f.status === "STALE_FEED").length ?? 0;
  const liveQ = perf.data?.live.filter((l) => l.verdict === "QUALIFIED") ?? [];
  const liveResolved = liveQ.reduce((a, l) => a + l.resolved, 0);
  const liveR = liveQ.reduce((a, l) => a + l.total_r, 0);

  return (
    <div className="space-y-4">
      <ErrorNote error={health.error || active.error || perf.error} />
      {active.data && active.data.qualified.length === 0 && <NoTradeBanner message={active.data.message ?? h?.message ?? ""} />}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Production strategies" value={h?.production_strategies ?? "—"} sub="passed every validation gate" tone={h && h.production_strategies > 0 ? "good" : "warn"} />
        <Kpi label="Qualified signals" value={active.data?.qualified.length ?? "—"} sub="active now" tone={active.data?.qualified.length ? "good" : undefined} />
        <Kpi label="Shadow signals" value={active.data?.shadow.length ?? "—"} sub="experimental, paper only" />
        <Kpi label="Live ledger result" value={liveResolved ? fmtR(liveR, 2) : "—"} sub={`${liveResolved} resolved qualified`} tone={liveResolved ? (liveR >= 0 ? "good" : "bad") : undefined} />
        <Kpi label="Feeds" value={`${fresh}/${h?.feeds.length ?? 25}`} sub={stale ? `${stale} STALE_FEED` : "no stale feeds"} tone={stale ? "bad" : "good"} />
        <Kpi label="Ledger" value={h?.ledger_length ?? "—"} sub={h?.ledger_head ? `head ${h.ledger_head.slice(0, 12)}…` : "empty"} />
      </div>

      <Card title="Market regime (E7)" right={<span className="font-mono text-[11px] text-muted">{scan.data?.generated_at ?? ""}</span>}>
        <div className="flex flex-wrap gap-2">
          {Object.entries(regimes).map(([reg, names]) => (
            <div key={reg} className={`rounded border bg-panel2 px-3 py-2 ${REGIME_COLOR[reg] ?? "text-slate-200 border-line"}`}>
              <div className="font-mono text-[11px] font-bold tracking-wide">{reg.replace(/_/g, " ")} · {names.length}</div>
              <div className="mt-0.5 max-w-[34rem] text-[11px] text-muted">{names.join(", ")}</div>
            </div>
          ))}
          {!Object.keys(regimes).length && <Empty>Waiting for the first scan…</Empty>}
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-[3fr_2fr]">
        <Card title="Cumulative R — walk-forward out-of-sample backtest (not live)" right={<span className="font-mono text-[11px] text-muted">{perf.data?.data_window ?? ""}</span>}>
          {perf.data && Object.values(perf.data.equity).some((e) => e.length) ? <EChart option={equityOption} height={300} /> : <Empty>No audit has run yet: run <code>python -m backend.validation.run_audit</code>.</Empty>}
          <div className="mt-3 grid grid-cols-3 gap-2 font-mono text-[11px]">
            {perf.data?.tiers.map((t) => (
              <div key={t.tier} className="rounded border border-line bg-panel2 px-2 py-1.5">
                <span style={{ color: TIER_COLORS[t.tier] }}>{t.tier}</span> · {t.n} trades · WR {fmtPct(t.win_rate)} (target {fmtPct(t.target_wr_low, 0)}–{fmtPct(t.target_wr_high, 0)}) · {fmtR(t.expectancy_r)}
              </div>
            ))}
          </div>
        </Card>
        <Card title="Top signals">
          <div className="space-y-2">
            {active.data?.qualified.map((s) => <SignalRow key={s.id} s={s} onClick={() => onOpenSignal(s.id)} />)}
            {active.data && !active.data.qualified.length && <Empty>No qualified trade. Shadow signals below are paper-tracked only.</Empty>}
            {active.data?.shadow.slice(0, 6).map((s) => <SignalRow key={s.id} s={s} onClick={() => onOpenSignal(s.id)} />)}
          </div>
        </Card>
      </div>
    </div>
  );
}
