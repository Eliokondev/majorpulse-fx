import { useEffect, useRef, useState } from "react";
import { CandlestickSeries, ColorType, LineSeries, LineStyle, createChart, createSeriesMarkers } from "lightweight-charts";
import { fmtPx, fmtR } from "../data";

const OVERLAYS = [
  { key: "ema20", col: 5, color: "#60a5fa", label: "EMA 20" },
  { key: "ema50", col: 6, color: "#a78bfa", label: "EMA 50" },
  { key: "bb", cols: [7, 8, 9], color: "#64748b", label: "Bollinger" },
  { key: "levels", label: "Asian / PDH / PDL" },
];

export default function ChartDrawer({ signal, candlesUrl, onClose }) {
  const box = useRef(null);
  const [err, setErr] = useState(null);
  const [show, setShow] = useState({ ema20: true, ema50: true, bb: signal?.strategy === "C", levels: true });

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    if (!signal || !box.current) return;
    let chart, disposed = false;
    const prec = signal.pair.endsWith("JPY") ? 3 : 5;
    const h1 = signal.bar_minutes === 60 || signal.timeframe === "H1";
    fetch(candlesUrl(h1 ? `${signal.pair}_H1` : signal.pair), { cache: "no-store" })
      .then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then((js) => {
        if (disposed) return;
        chart = createChart(box.current, {
          autoSize: true,
          layout: { background: { type: ColorType.Solid, color: "#0B0F19" }, textColor: "#94a3b8", fontSize: 11 },
          grid: { vertLines: { color: "#141c2b" }, horzLines: { color: "#141c2b" } },
          rightPriceScale: { borderColor: "#1f2a3d" },
          timeScale: { borderColor: "#1f2a3d", timeVisible: true, secondsVisible: false },
          crosshair: { mode: 0 },
          localization: { priceFormatter: (p) => p.toFixed(prec) },
        });
        const rows = js.rows;
        const candles = chart.addSeries(CandlestickSeries, {
          upColor: "#10B981", downColor: "#F43F5E", borderVisible: false, wickUpColor: "#10B981", wickDownColor: "#F43F5E",
          priceFormat: { type: "price", precision: prec, minMove: 10 ** -prec },
        });
        candles.setData(rows.map((r) => ({ time: r[0], open: r[1], high: r[2], low: r[3], close: r[4] })));
        const line = (col, color, width = 1, style = LineStyle.Solid) => {
          const s = chart.addSeries(LineSeries, { color, lineWidth: width, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
          s.setData(rows.filter((r) => r[col] != null).map((r) => ({ time: r[0], value: r[col] })));
        };
        if (show.ema20) line(5, "#60a5fa");
        if (show.ema50) line(6, "#a78bfa");
        if (show.bb) { line(7, "#475569", 1, LineStyle.Dashed); line(8, "#64748b", 1, LineStyle.Dotted); line(9, "#475569", 1, LineStyle.Dashed); }

        const pl = (price, color, title, style = LineStyle.Solid, width = 2) =>
          price != null && candles.createPriceLine({ price, color, title, lineWidth: width, lineStyle: style, axisLabelVisible: true });
        pl(signal.entry, "#e5e7eb", signal.entry_type === "LIMIT" ? "LIMIT" : "ENTRY");
        pl(signal.sl, "#F43F5E", "SL");
        pl(signal.tp, "#10B981", `TP ${signal.tier}`);
        if (signal.be_moved) pl(signal.entry, "#F59E0B", "BE STOP", LineStyle.Dashed, 1);
        if (signal.barrier_price != null) pl(signal.barrier_price, "#F59E0B", "STRUCT BARRIER", LineStyle.LargeDashed, 1);
        if (show.levels && js.levels) {
          const L = js.levels;
          pl(L.asian_high, "#38bdf8", "Asia H", LineStyle.Dotted, 1);
          pl(L.asian_low, "#38bdf8", "Asia L", LineStyle.Dotted, 1);
          pl(L.pdh, "#c084fc", "PDH", LineStyle.Dotted, 1);
          pl(L.pdl, "#c084fc", "PDL", LineStyle.Dotted, 1);
        }
        const t = Math.floor(new Date(signal.signal_time).getTime() / 1000) - 60 * (signal.bar_minutes || 15);
        const nearest = rows.reduce((best, r) => (Math.abs(r[0] - t) < Math.abs(best - t) ? r[0] : best), rows[0]?.[0]);
        if (nearest && Math.abs(nearest - t) < 3600 * 6) {
          createSeriesMarkers(candles, [{
            time: nearest, position: signal.direction > 0 ? "belowBar" : "aboveBar",
            color: signal.direction > 0 ? "#10B981" : "#F43F5E", shape: signal.direction > 0 ? "arrowUp" : "arrowDown", text: signal.side,
          }]);
        }
        chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, rows.length - 140), to: rows.length + 8 });
        setErr(null);
      })
      .catch((e) => setErr(`Chart data unavailable (${e.message})`));
    return () => { disposed = true; chart?.remove(); };
  }, [signal, candlesUrl, show]);

  if (!signal) return null;
  const buy = signal.direction > 0;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/60" onClick={onClose}>
      <aside onClick={(e) => e.stopPropagation()} className="flex h-full w-full max-w-4xl flex-col border-l border-line bg-ink shadow-2xl">
        <div className="flex items-center justify-between border-b border-line px-5 py-3">
          <div className="flex items-center gap-3">
            <h2 className="text-xl font-bold text-white">{signal.symbol}</h2>
            <span className={`rounded-md px-2 py-0.5 text-xs font-black ${buy ? "bg-buy text-ink" : "bg-sell text-white"}`}>{signal.side}</span>
            <span className="text-sm text-slate-400">{signal.strategy_name} · {signal.tier} · {signal.bar_minutes === 60 || signal.timeframe === "H1" ? "H1" : "M15"}</span>
          </div>
          <button onClick={onClose} className="rounded-md px-2 py-1 text-slate-400 ring-1 ring-line hover:text-white">Close ✕</button>
        </div>
        <div className="flex flex-wrap gap-1.5 border-b border-line px-5 py-2">
          {OVERLAYS.map((o) => (
            <button key={o.key} onClick={() => setShow((s) => ({ ...s, [o.key]: !s[o.key] }))}
              className={`rounded px-2 py-0.5 text-[11px] ring-1 ${show[o.key] ? "bg-panel2 text-slate-200 ring-slate-500" : "text-slate-500 ring-line"}`}>
              {o.color && <span className="mr-1 inline-block h-1.5 w-3 rounded align-middle" style={{ background: o.color }} />}{o.label}
            </button>
          ))}
        </div>
        <div className="relative min-h-0 flex-1">
          <div ref={box} className="absolute inset-0" />
          {err && <div className="absolute inset-0 flex items-center justify-center text-sm text-slate-500">{err}</div>}
        </div>
        <div className="grid grid-cols-2 gap-3 border-t border-line px-5 py-3 text-sm sm:grid-cols-4">
          <div><div className="text-[10px] uppercase text-slate-500">Entry</div><div className="num text-white">{fmtPx(signal.pair, signal.entry)}</div></div>
          <div><div className="text-[10px] uppercase text-slate-500">Stop · {signal.sl_pips}p</div><div className="num text-sell">{fmtPx(signal.pair, signal.sl)}</div></div>
          <div><div className="text-[10px] uppercase text-slate-500">Target · {signal.tp_pips}p</div><div className="num text-buy">{fmtPx(signal.pair, signal.tp)}</div></div>
          <div><div className="text-[10px] uppercase text-slate-500">{signal.r != null ? "Result" : "Floating"}</div><div className="num text-white">{fmtR(signal.r ?? signal.floating_r)}</div></div>
          <div className="col-span-2 text-xs text-amber-300/90 sm:col-span-4">Opposing structure: {signal.barrier_label}</div>
        </div>
      </aside>
    </div>
  );
}
