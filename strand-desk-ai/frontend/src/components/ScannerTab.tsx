import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { fmtNum, fmtPrice, fmtTime, useApi } from "../utils/api";
import type { EngineValue, ScannerResponse, ScannerRow } from "../types/api";
import { Badge, Card, ErrorNote, feedTone, statusTone, verdictTone } from "./ui";

const num = (v: EngineValue | undefined) => (typeof v === "number" ? v : null);

function Votes({ row }: { row: ScannerRow }) {
  const v = row.strands.filter((s) => s.validated);
  const up = v.filter((s) => s.vote > 0).length;
  const dn = v.filter((s) => s.vote < 0).length;
  return (
    <div className="flex items-center gap-1" title={`${up} long / ${dn} short of ${v.length} validated strands`}>
      <div className="flex h-2 w-24 overflow-hidden rounded bg-panel2">
        <div className="bg-emerald-500" style={{ width: `${(up / v.length) * 100}%` }} />
        <div className="ml-auto bg-crimson-500" style={{ width: `${(dn / v.length) * 100}%` }} />
      </div>
      <span className="font-mono text-[10px] text-muted">{up}/{dn}</span>
    </div>
  );
}

function fmtVal(v: EngineValue): string {
  if (v == null) return "—";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") return Math.abs(v) >= 1000 ? v.toFixed(0) : Math.abs(v) < 0.001 && v !== 0 ? v.toExponential(2) : v.toFixed(3);
  return v;
}

export function ScannerTab({ version }: { version: number }) {
  const { data, error } = useApi<ScannerResponse>("/api/scanner", version);
  const [open, setOpen] = useState<string | null>(null);
  const [cls, setCls] = useState<string>("all");
  const rows = (data?.rows ?? []).filter((r) => cls === "all" || r.asset_class === cls);

  return (
    <div className="space-y-4">
      <ErrorNote error={error} />
      <Card title={`9-engine telemetry · ${data?.rows.length ?? 0} instruments`} right={
        <div className="flex items-center gap-2">
          {["all", "crypto", "fx", "metal", "index"].map((c) => (
            <button key={c} onClick={() => setCls(c)} className={`rounded px-2 py-0.5 font-mono text-[11px] ${cls === c ? "bg-panel2 text-slate-100 ring-1 ring-line" : "text-muted"}`}>{c}</button>
          ))}
          <span className="font-mono text-[11px] text-muted">{data?.generated_at} · {data?.scan_duration_s ?? "—"}s</span>
        </div>}>
        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="text-muted">
              <tr>{["", "instrument", "mode", "price", "24h", "feed", "regime", "E1 RSI", "E1 ROC4", "E3 fund z", "E4 OI", "E5 liq↑/↓ ATR", "E6 ATR pct", "E6 squeeze", "E8 corr", "E9 shock", "strands", "setups"].map((h) => <th key={h} className="whitespace-nowrap px-2 py-1.5 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const e = r.engines;
                const isOpen = open === r.symbol;
                const chg = r.change_24h_pct;
                const live = r.candidates.filter((c) => c.verdict !== "REJECTED").length;
                return (
                  <Fragment key={r.symbol}>
                    <tr onClick={() => setOpen(isOpen ? null : r.symbol)} className="cursor-pointer border-t border-line hover:bg-panel2">
                      <td className="px-1">{isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}</td>
                      <td className="whitespace-nowrap px-2 py-1.5 text-slate-100">{r.display}</td>
                      <td className="px-2"><span className="text-[10px] text-muted">{r.mode === "CRYPTO_LIVE" ? "LIVE" : "HTF"}</span></td>
                      <td className="px-2 tabular-nums text-slate-200">{fmtPrice(r.price)}</td>
                      <td className={`px-2 tabular-nums ${chg == null ? "" : chg >= 0 ? "text-emerald-400" : "text-crimson-400"}`}>{chg == null ? "—" : `${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%`}</td>
                      <td className="px-2"><Badge tone={feedTone(r.feed.status)} title={`age ${Math.round(r.feed.age_open_seconds ?? 0)}s of open market, limit ${r.feed.limit_seconds}s`}>{r.feed.status.replace("_FEED", "")}</Badge></td>
                      <td className="whitespace-nowrap px-2 text-[10px]">{r.regime?.replace(/_/g, " ") ?? "—"}</td>
                      <td className="px-2 tabular-nums">{fmtNum(num(e.E1_momentum?.rsi), 1)}</td>
                      <td className="px-2 tabular-nums">{fmtNum(num(e.E1_momentum?.roc4_atr), 2)}</td>
                      <td className="px-2 tabular-nums">{r.asset_class === "crypto" ? fmtNum(num(e.E3_funding?.funding_z), 2) : "N/A"}</td>
                      <td className="whitespace-nowrap px-2 text-[10px]">{r.asset_class === "crypto" ? String(e.E4_open_interest?.oi_quadrant ?? "—") : "N/A"}</td>
                      <td className="px-2 tabular-nums">{fmtNum(num(e.E5_liquidation?.liq_dist_up_atr), 1)}/{fmtNum(num(e.E5_liquidation?.liq_dist_dn_atr), 1)}</td>
                      <td className="px-2 tabular-nums">{fmtNum(num(e.E6_volatility?.atr_pct_rank), 2)}</td>
                      <td className="px-2">{e.E6_volatility?.squeeze_on ? <span className="text-violet-300">ON</span> : "—"}</td>
                      <td className="px-2 tabular-nums">{fmtNum(num(e.E8_cross_market?.corr_ref), 2)}</td>
                      <td className="px-2">{e.E9_shock?.market_shock ? <span className="text-amber-400">MARKET</span> : e.E9_shock?.local_shock ? <span className="text-amber-400">LOCAL</span> : "—"}</td>
                      <td className="px-2"><Votes row={r} /></td>
                      <td className="px-2">{r.candidates.length ? <span className={live ? "text-emerald-400" : "text-muted"}>{live}/{r.candidates.length}</span> : "—"}</td>
                    </tr>
                    {isOpen && (
                      <tr className="border-t border-line bg-panel2/60">
                        <td colSpan={18} className="px-3 py-3">
                          <div className="grid gap-3 lg:grid-cols-3">
                            <div>
                              <div className="mb-1 text-[10px] uppercase tracking-[0.14em] text-muted">Engines · bar {fmtTime(r.bar_ts)}</div>
                              {Object.entries(r.engines).map(([eng, vals]) => (
                                <div key={eng} className="mb-1.5">
                                  <div className="text-slate-300">{eng.replace(/_/g, " ")}</div>
                                  <div className="flex flex-wrap gap-x-3 text-muted">{Object.entries(vals).map(([k, v]) => <span key={k}>{k}: <span className="text-slate-200">{fmtVal(v)}</span></span>)}</div>
                                </div>
                              ))}
                            </div>
                            <div>
                              <div className="mb-1 text-[10px] uppercase tracking-[0.14em] text-muted">Strand votes (routed: {r.routed_families.join(", ") || "none"})</div>
                              <div className="grid grid-cols-2 gap-x-3">
                                {r.strands.map((s) => (
                                  <div key={s.id} className="flex justify-between">
                                    <span className={s.validated ? "text-slate-300" : "text-muted italic"}>{s.id} {s.name}{s.validated ? "" : " (live-only)"}</span>
                                    <span className={s.vote > 0 ? "text-emerald-400" : s.vote < 0 ? "text-crimson-400" : "text-muted"}>{s.vote > 0 ? "▲" : s.vote < 0 ? "▼" : "·"}</span>
                                  </div>
                                ))}
                              </div>
                            </div>
                            <div>
                              <div className="mb-1 text-[10px] uppercase tracking-[0.14em] text-muted">Setups on the last closed bar</div>
                              {r.candidates.length ? r.candidates.map((c, i) => (
                                <div key={i} className="mb-2 rounded border border-line p-2">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <Badge tone={verdictTone(c.verdict)}>{c.verdict}</Badge>
                                    <span className={c.direction === "LONG" ? "text-emerald-400" : "text-crimson-400"}>{c.direction}</span>
                                    <span>{c.family} {c.family_name}</span><Badge tone="info">{c.tier}</Badge>
                                    <Badge tone={statusTone(c.strategy_status)}>{c.strategy_status}</Badge>
                                  </div>
                                  <div className="mt-1 text-muted">p {c.probability?.toFixed(3) ?? "—"} · failed: {c.stages.filter((s) => !s.passed).map((s) => s.stage).join(", ") || "none"}</div>
                                </div>
                              )) : <div className="text-muted">No family trigger on this bar.</div>}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
