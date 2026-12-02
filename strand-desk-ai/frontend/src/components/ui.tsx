import { useEffect, useRef, type ReactNode } from "react";
import * as echarts from "echarts";
import type { FeedState, StrategyState, Verdict, SignalState } from "../types/api";

export function Card({ title, right, children, className = "" }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-lg border border-line bg-panel ${className}`}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
          <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">{title}</h2>
          {right}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

const TONE: Record<string, string> = {
  good: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
  warn: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  bad: "border-crimson-500/40 bg-crimson-500/10 text-crimson-400",
  info: "border-sky-500/40 bg-sky-500/10 text-sky-300",
  muted: "border-line bg-panel2 text-muted",
};

export function Badge({ tone = "muted", children, title }: { tone?: keyof typeof TONE; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide ${TONE[tone]}`}>
      {children}
    </span>
  );
}

export const statusTone = (s: StrategyState | string): keyof typeof TONE =>
  s === "PRODUCTION" ? "good" : s === "EXPERIMENTAL" ? "warn" : s === "RETIRED" ? "bad" : "muted";
export const feedTone = (s: FeedState): keyof typeof TONE => (s === "FRESH" ? "good" : s === "MARKET_CLOSED" ? "muted" : "bad");
export const verdictTone = (v: Verdict | string): keyof typeof TONE => (v === "QUALIFIED" ? "good" : v === "SHADOW" ? "warn" : "muted");
export const stateTone = (s: SignalState): keyof typeof TONE => (s === "TP_HIT" ? "good" : s === "SL_HIT" ? "bad" : s === "EXPIRED" ? "muted" : "info");

export function Kpi({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "good" | "bad" | "warn" }) {
  const color = tone === "good" ? "text-emerald-400" : tone === "bad" ? "text-crimson-400" : tone === "warn" ? "text-amber-400" : "text-slate-100";
  return (
    <div className="rounded-lg border border-line bg-panel px-4 py-3">
      <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{label}</div>
      <div className={`mt-1 font-mono text-xl tabular-nums ${color}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-muted">{sub}</div>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded border border-dashed border-line px-4 py-6 text-center text-sm text-muted">{children}</div>;
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded border border-crimson-500/40 bg-crimson-500/10 px-3 py-2 font-mono text-xs text-crimson-400">{error}</div>;
}

export function NoTradeBanner({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-amber-500/40 bg-amber-500/[0.07] px-4 py-3 font-mono text-[13px] font-semibold tracking-wide text-amber-400">
      {message}
    </div>
  );
}

export function EChart({ option, height = 280 }: { option: echarts.EChartsCoreOption; height?: number }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    chart.current = echarts.init(ref.current, undefined, { renderer: "canvas" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.current?.dispose();
      chart.current = null;
    };
  }, []);
  useEffect(() => {
    chart.current?.setOption(option, true);
  }, [option]);
  return <div ref={ref} style={{ height }} className="w-full" />;
}

export const chartBase = {
  backgroundColor: "transparent",
  textStyle: { color: "#9aa6bf", fontFamily: "JetBrains Mono, Menlo, monospace", fontSize: 11 },
  grid: { left: 48, right: 16, top: 28, bottom: 32 },
  tooltip: { trigger: "axis", backgroundColor: "#0f1524", borderColor: "#1d2740", textStyle: { color: "#e2e8f0" } },
  legend: { textStyle: { color: "#9aa6bf" }, top: 0 },
};

export const axisStyle = {
  axisLine: { lineStyle: { color: "#1d2740" } },
  splitLine: { lineStyle: { color: "#151d31" } },
  axisLabel: { color: "#7d8aa6" },
};

export const TIER_COLORS: Record<string, string> = { "1:1": "#38bdf8", "1:1.5": "#a78bfa", "1:2": "#fbbf24" };
