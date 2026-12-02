import { CURRENCIES } from "../data";

function color(v) {
  const a = Math.min(1, Math.abs(v) / 100);
  return v >= 0 ? `rgba(16,185,129,${0.12 + a * 0.6})` : `rgba(244,63,94,${0.12 + a * 0.6})`;
}

function Spark({ data, up }) {
  if (!data || data.length < 2) return null;
  const w = 64, h = 18;
  const min = Math.min(...data, -10), max = Math.max(...data, 10);
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * w},${h - ((v - min) / (max - min || 1)) * h}`).join(" ");
  return <svg width={w} height={h} className="opacity-70"><polyline points={pts} fill="none" stroke={up ? "#34d399" : "#fb7185"} strokeWidth="1.3" /></svg>;
}

export default function StrengthStrip({ strength }) {
  const scores = strength?.scores || {};
  const ranks = strength?.ranks || {};
  const ordered = [...CURRENCIES].sort((a, b) => (scores[b] ?? 0) - (scores[a] ?? 0));
  return (
    <section className="rounded-xl border border-line bg-panel/60 p-3">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">8-Currency Relative Strength</h2>
        <span className="text-[11px] text-slate-500">4h + 24h ROC & EMA slope · −100…+100 · Top-3 vs Bottom-3 gate, spread ≥ 40</span>
      </div>
      <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-8">
        {ordered.map((c) => {
          const v = scores[c];
          return (
            <div key={c} className="relative overflow-hidden rounded-lg px-2.5 py-2 ring-1 ring-white/5" style={{ background: v == null ? "#151d2e" : color(v) }}>
              <div className="flex items-baseline justify-between">
                <span className="text-sm font-bold text-white">{c}</span>
                <span className="text-[10px] text-white/60">#{ranks[c] ?? "–"}</span>
              </div>
              <div className="num text-lg font-semibold text-white">{v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(0)}`}</div>
              <Spark data={strength?.history?.[c]} up={(v ?? 0) >= 0} />
            </div>
          );
        })}
      </div>
    </section>
  );
}
