import { useState } from "react";
import { fmtPct, fmtR, fmtTime, shortHash, useApi } from "../utils/api";
import type { BriefingsResponse, ResearchResponse } from "../types/api";
import { Badge, Card, Empty, ErrorNote, TIER_COLORS, statusTone } from "./ui";

export function ResearchTab({ version }: { version: number }) {
  const research = useApi<ResearchResponse>("/api/research/strands", version);
  const briefs = useApi<BriefingsResponse>("/api/briefings/daily?limit=30", version);
  const [openBrief, setOpenBrief] = useState<number | null>(null);
  const r = research.data;
  const validated = r?.strands.filter((s) => s.validated).length ?? 0;

  return (
    <div className="space-y-4">
      <ErrorNote error={research.error || briefs.error} />
      <div className="grid gap-4 xl:grid-cols-[3fr_2fr]">
        <Card title={`Strand registry · ${validated} validated + ${(r?.strands.length ?? 0) - validated} live-only`}>
          <div className="max-h-[38rem] overflow-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="sticky top-0 bg-panel text-muted"><tr>{["id", "strand", "engine", "kind", "rule", "data", "now ▲/▼"].map((h) => <th key={h} className="px-2 py-1.5 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {r?.strands.map((s) => (
                  <tr key={s.id} className="border-t border-line align-top">
                    <td className="px-2 py-1.5 font-mono text-slate-200">{s.id}</td>
                    <td className="px-2 py-1.5"><div className="text-slate-200">{s.name}</div><div className="text-muted">{s.description}</div></td>
                    <td className="px-2 font-mono">{s.engine}</td>
                    <td className="px-2">{s.kind}</td>
                    <td className="px-2 font-mono text-muted">{s.formula}</td>
                    <td className="px-2">{s.validated ? s.data : <Badge tone="warn">live only</Badge>}</td>
                    <td className="px-2 font-mono"><span className="text-emerald-400">{s.long_votes}</span>/<span className="text-crimson-400">{s.short_votes}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <div className="space-y-4">
          <Card title="Strategy families & status">
            <div className="space-y-2">
              {r?.families.map((f) => (
                <div key={f.code} className="rounded border border-line bg-panel2 p-2.5">
                  <div className="flex items-center gap-2"><span className="font-mono text-xs font-bold text-slate-100">{f.code}</span><span className="text-sm text-slate-200">{f.name}</span>{f.crypto_only && <Badge tone="info">crypto</Badge>}</div>
                  <div className="mt-0.5 text-[11px] text-muted">{f.description}</div>
                  <div className="mt-0.5 text-[10px] text-muted">regimes: {f.regimes.join(", ")}</div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {r.strategies.filter((s) => s.family === f.code).map((s) => (
                      <span key={s.tier} className="flex items-center gap-1 font-mono text-[10px]">
                        <span style={{ color: TIER_COLORS[s.tier] }}>{s.tier}</span><Badge tone={statusTone(s.status)}>{s.status}</Badge>
                        <span className="text-muted">{s.n} · {fmtPct(s.win_rate, 0)} · {fmtR(s.expectancy_r, 2)}</span>
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </Card>
          <Card title="Automated daily briefings (00:00 UTC)">
            <div className="space-y-2">
              {briefs.data?.briefings.map((b) => (
                <div key={b.seq} className="rounded border border-line bg-panel2">
                  <button onClick={() => setOpenBrief(openBrief === b.seq ? null : b.seq)} className="w-full px-3 py-2 text-left">
                    <div className="flex justify-between font-mono text-[11px] text-muted"><span>{b.date} · #{b.seq}</span><span>{fmtTime(b.ts)}</span></div>
                    <div className="text-sm text-slate-200">{b.headline}</div>
                  </button>
                  {openBrief === b.seq && (
                    <div className="space-y-2 border-t border-line px-3 py-2 text-[11px]">
                      {Object.entries(b.sections).map(([k, lines]) => (
                        <div key={k}><div className="font-semibold text-slate-300">{k}</div><ul className="list-disc pl-4 text-muted">{lines.map((l, i) => <li key={i}>{l}</li>)}</ul></div>
                      ))}
                      <div className="font-mono text-muted">ledger hash {shortHash(b.record_hash, 24)}</div>
                    </div>
                  )}
                </div>
              ))}
              {briefs.data && !briefs.data.briefings.length && <Empty>The first briefing is written at 00:00 UTC (or from Health & Admin → Write briefing now).</Empty>}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
