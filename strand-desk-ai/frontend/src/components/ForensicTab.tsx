import { useMemo, useState } from "react";
import { fmtNum, fmtPct, fmtR, useApi } from "../utils/api";
import type { PerformanceResponse } from "../types/api";
import { Badge, Card, EChart, Empty, ErrorNote, TIER_COLORS, axisStyle, chartBase, statusTone } from "./ui";

export function ForensicTab({ version }: { version: number }) {
  const { data, error } = useApi<PerformanceResponse>("/api/analytics/performance", version);
  const [coneTier, setConeTier] = useState("1:2");
  const [labTier, setLabTier] = useState(1.5);
  const [labP, setLabP] = useState(0.55);
  const [labCost, setLabCost] = useState(0.08);

  const reliabilityOption = useMemo(() => {
    const byTier: Record<string, [number, number, number][]> = {};
    for (const b of data?.reliability ?? []) (byTier[b.tier] ??= []).push([b.mean_predicted, b.observed, b.n]);
    return {
      ...chartBase,
      tooltip: { trigger: "item", formatter: (p: { seriesName: string; value: number[] }) => `${p.seriesName}<br/>predicted ${p.value[0].toFixed(3)}<br/>observed ${p.value[1].toFixed(3)}<br/>n ${p.value[2] ?? ""}` },
      xAxis: { type: "value", min: 0, max: 1, name: "predicted p", nameLocation: "middle", nameGap: 22, ...axisStyle },
      yAxis: { type: "value", min: 0, max: 1, name: "observed", ...axisStyle },
      series: [
        { name: "perfect calibration", type: "line", data: [[0, 0], [1, 1]], showSymbol: false, lineStyle: { type: "dashed", color: "#475569" } },
        ...Object.entries(byTier).map(([tier, pts]) => ({
          name: tier, type: "line", data: pts, symbolSize: (v: number[]) => Math.max(5, Math.min(18, Math.sqrt(v[2]))),
          lineStyle: { color: TIER_COLORS[tier] }, itemStyle: { color: TIER_COLORS[tier] },
        })),
      ],
    };
  }, [data]);

  const coneOption = useMemo(() => {
    const cone = data?.cones[coneTier] ?? [];
    const x = cone.map((c) => c.trade);
    return {
      ...chartBase,
      xAxis: { type: "category", data: x, name: "trade #", nameLocation: "middle", nameGap: 22, ...axisStyle },
      yAxis: { type: "value", name: "cum R", ...axisStyle },
      series: [
        // stackStrategy "all": the band must sit on p05 even when p05 is negative
        { name: "p05", type: "line", data: cone.map((c) => +c.p05.toFixed(3)), showSymbol: false, stack: "band", stackStrategy: "all", lineStyle: { opacity: 0.5, color: TIER_COLORS[coneTier], type: "dotted" }, areaStyle: { opacity: 0 } },
        { name: "p05–p95 band", type: "line", data: cone.map((c) => +(c.p95 - c.p05).toFixed(3)), showSymbol: false, stack: "band", stackStrategy: "all", lineStyle: { opacity: 0 }, areaStyle: { color: TIER_COLORS[coneTier], opacity: 0.18 }, tooltip: { show: false } },
        { name: "median", type: "line", data: cone.map((c) => +c.p50.toFixed(3)), showSymbol: false, lineStyle: { color: TIER_COLORS[coneTier], width: 2 } },
        { name: "p95", type: "line", data: cone.map((c) => +c.p95.toFixed(3)), showSymbol: false, lineStyle: { opacity: 0.5, color: TIER_COLORS[coneTier], type: "dotted" } },
      ],
    };
  }, [data, coneTier]);

  const breakeven = (1 + labCost) / (1 + labTier);
  const labE = labP * labTier - (1 - labP) - labCost;

  return (
    <div className="space-y-4">
      <ErrorNote error={error} />
      {!data?.audit_run_id && <Empty>No validation audit found. Run <code>python -m backend.validation.run_audit</code>.</Empty>}
      <Card title={`Out-of-sample walk-forward by R:R tier · audit ${data?.audit_run_id ?? "—"}`} right={<span className="font-mono text-[11px] text-muted">{data?.data_window}</span>}>
        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-xs">
            <thead className="text-muted"><tr>{["tier", "target WR", "OOS trades", "observed WR", "calibrated WR (90% CI)", "PF", "expectancy", "max DD", "MC DD p95", "Brier / base", "rule-only baseline"].map((h) => <th key={h} className="px-2 py-1.5 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {data?.tiers.map((t) => {
                const inRange = t.calibrated_wr != null && t.calibrated_wr >= t.target_wr_low && t.calibrated_wr <= t.target_wr_high;
                return (
                  <tr key={t.tier} className="border-t border-line">
                    <td className="px-2 py-1.5" style={{ color: TIER_COLORS[t.tier] }}>{t.tier}</td>
                    <td className="px-2">{fmtPct(t.target_wr_low, 0)}–{fmtPct(t.target_wr_high, 0)}</td>
                    <td className="px-2 tabular-nums">{t.n}</td>
                    <td className="px-2 tabular-nums">{fmtPct(t.win_rate)}</td>
                    <td className={`px-2 tabular-nums ${inRange ? "text-emerald-400" : "text-crimson-400"}`}>{fmtPct(t.calibrated_wr)} {t.calibrated_ci && `(${fmtPct(t.calibrated_ci[0])}–${fmtPct(t.calibrated_ci[1])})`}</td>
                    <td className="px-2 tabular-nums">{fmtNum(t.profit_factor)}</td>
                    <td className={`px-2 tabular-nums ${(t.expectancy_r ?? 0) > 0 ? "text-emerald-400" : "text-crimson-400"}`}>{fmtR(t.expectancy_r)}</td>
                    <td className="px-2 tabular-nums">{fmtNum(t.max_drawdown_r, 1)}R</td>
                    <td className="px-2 tabular-nums">{fmtNum(t.mc_dd_p95, 1)}R</td>
                    <td className="px-2 tabular-nums">{fmtNum(t.brier, 4)} / {fmtNum(t.base_brier, 4)}</td>
                    <td className="px-2 tabular-nums text-muted">{t.baseline_n} · {fmtR(t.baseline_expectancy_r)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="R:R laboratory">
          <div className="space-y-3 text-xs">
            <label className="block">reward multiple: <b className="font-mono">{labTier.toFixed(2)}R</b>
              <input type="range" min={0.5} max={3} step={0.05} value={labTier} onChange={(e) => setLabTier(+e.target.value)} className="w-full accent-emerald-500" /></label>
            <label className="block">win probability: <b className="font-mono">{fmtPct(labP)}</b>
              <input type="range" min={0.2} max={0.85} step={0.005} value={labP} onChange={(e) => setLabP(+e.target.value)} className="w-full accent-emerald-500" /></label>
            <label className="block">round-trip cost: <b className="font-mono">{labCost.toFixed(2)}R</b>
              <input type="range" min={0} max={0.4} step={0.01} value={labCost} onChange={(e) => setLabCost(+e.target.value)} className="w-full accent-emerald-500" /></label>
            <div className="grid grid-cols-2 gap-2 font-mono">
              <div className="rounded border border-line bg-panel2 p-2"><div className="text-muted">breakeven WR</div><div className="text-lg text-slate-100">{fmtPct(breakeven)}</div></div>
              <div className="rounded border border-line bg-panel2 p-2"><div className="text-muted">expectancy</div><div className={`text-lg ${labE > 0 ? "text-emerald-400" : "text-crimson-400"}`}>{fmtR(labE, 3)}</div></div>
            </div>
            <p className="text-muted">E = p·R − (1 − p) − cost. Directive targets: 1:1 at 65–72%, 1:1.5 at 60–66%, 1:2 at 52–60%.</p>
          </div>
        </Card>
        <Card title="Reliability (calibration) curve — all OOS candidates">
          {data?.reliability.length ? <EChart option={reliabilityOption} height={300} /> : <Empty>No reliability data.</Empty>}
        </Card>
        <Card title="Block-bootstrap Monte Carlo cone (500 paths)" right={
          <div className="flex gap-1">{["1:1", "1:1.5", "1:2"].map((t) => <button key={t} onClick={() => setConeTier(t)} className={`rounded px-1.5 font-mono text-[11px] ${coneTier === t ? "bg-panel2 text-slate-100 ring-1 ring-line" : "text-muted"}`}>{t}</button>)}</div>}>
          {(data?.cones[coneTier] ?? []).length ? <EChart option={coneOption} height={300} /> : <Empty>Too few OOS trades for a cone.</Empty>}
        </Card>
      </div>

      <Card title="Strategy × tier gate results">
        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="text-muted"><tr>{["family", "tier", "status", "n", "WR", "cal. WR", "PF", "E", "delay+1.5×cost", "half-life", "DSR", "boot p", "MC DD95", "why not PRODUCTION"].map((h) => <th key={h} className="whitespace-nowrap px-2 py-1.5 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {data?.strategies.map((s) => (
                <tr key={`${s.family}${s.tier}`} className="border-t border-line align-top">
                  <td className="whitespace-nowrap px-2 py-1 text-slate-200">{s.family} {s.family_name}</td>
                  <td className="px-2" style={{ color: TIER_COLORS[s.tier] }}>{s.tier}</td>
                  <td className="px-2"><Badge tone={statusTone(s.status)}>{s.status}</Badge></td>
                  <td className="px-2 tabular-nums">{s.n}</td>
                  <td className="px-2 tabular-nums">{fmtPct(s.win_rate)}</td>
                  <td className="px-2 tabular-nums">{fmtPct(s.calibrated_wr)}</td>
                  <td className="px-2 tabular-nums">{fmtNum(s.profit_factor)}</td>
                  <td className={`px-2 tabular-nums ${(s.expectancy_r ?? 0) > 0 ? "text-emerald-400" : "text-crimson-400"}`}>{fmtR(s.expectancy_r)}</td>
                  <td className="px-2 tabular-nums">{fmtR(s.delayed_expectancy_r)}</td>
                  <td className="px-2 tabular-nums">{s.half_life_minutes == null ? "—" : `${s.half_life_minutes.toFixed(0)}m`}</td>
                  <td className="px-2 tabular-nums">{fmtNum(s.dsr, 3)}</td>
                  <td className="px-2 tabular-nums">{fmtNum(s.bootstrap_p, 3)}</td>
                  <td className="px-2 tabular-nums">{fmtNum(s.mc_dd_p95, 1)}</td>
                  <td className="min-w-[16rem] px-2 text-muted">{s.failed_gates.join("; ") || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
