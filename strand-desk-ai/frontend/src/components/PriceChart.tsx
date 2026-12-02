import { useEffect, useRef } from "react";
import { createChart, LineStyle, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import { useApi } from "../utils/api";
import type { CandlesResponse } from "../types/api";

export interface Level { price: number; color: string; title: string }

/** lightweight-charts v4.2.0 candlestick chart with entry / stop / target price lines. */
export function PriceChart({ symbol, interval, levels, version, height = 360 }: {
  symbol: string; interval: string; levels: Level[]; version: number; height?: number;
}) {
  const box = useRef<HTMLDivElement | null>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const { data, error } = useApi<CandlesResponse>(`/api/candles?symbol=${encodeURIComponent(symbol)}&interval=${interval}&limit=400`, version);

  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, {
      height,
      layout: { background: { color: "transparent" }, textColor: "#9aa6bf", fontFamily: "JetBrains Mono, Menlo, monospace" },
      grid: { vertLines: { color: "#131b2e" }, horzLines: { color: "#131b2e" } },
      rightPriceScale: { borderColor: "#1d2740" },
      timeScale: { borderColor: "#1d2740", timeVisible: true, secondsVisible: false },
      crosshair: { mode: 0 },
    });
    series.current = c.addCandlestickSeries({
      upColor: "#10b981", downColor: "#e5484d", borderUpColor: "#10b981", borderDownColor: "#e5484d",
      wickUpColor: "#34d399", wickDownColor: "#f87171",
    });
    chart.current = c;
    const ro = new ResizeObserver(() => box.current && c.applyOptions({ width: box.current.clientWidth }));
    ro.observe(box.current);
    return () => {
      ro.disconnect();
      c.remove();
      chart.current = null;
      series.current = null;
    };
  }, [height]);

  useEffect(() => {
    const s = series.current;
    if (!s || !data) return;
    s.setData(data.candles.map((k) => ({ time: k.time as UTCTimestamp, open: k.open, high: k.high, low: k.low, close: k.close })));
    const lines = levels.map((l) =>
      s.createPriceLine({ price: l.price, color: l.color, lineWidth: 2, lineStyle: l.title === "ENTRY" ? LineStyle.Solid : LineStyle.Dashed, axisLabelVisible: true, title: l.title }),
    );
    chart.current?.timeScale().fitContent();
    return () => {
      for (const ln of lines) s.removePriceLine(ln);
    };
  }, [data, levels]);

  return (
    <div>
      {error && <div className="mb-2 font-mono text-xs text-crimson-400">{error}</div>}
      <div ref={box} className="w-full" />
    </div>
  );
}
