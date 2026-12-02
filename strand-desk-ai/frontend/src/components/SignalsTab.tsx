import { useEffect, useMemo, useState } from "react";
import { Check, Copy } from "lucide-react";
import { copyText, fmtPct, fmtPrice, fmtR, fmtTime, shortHash, useApi } from "../utils/api";
import type { ActiveSignalsResponse, Signal, SignalHistoryResponse } from "../types/api";
import { Badge, Card, Empty, ErrorNote, NoTradeBanner, stateTone, statusTone } from "./ui";
import { PriceChart, type Level } from "./PriceChart";
import { SignalRow } from "./OverviewTab";

const TIER_FILTERS = ["ALL", "1:1", "1:1.5", "1:2"] as const;

function tradeTicket(s: Signal): string {
  return [
    `STRAND DESK ${s.verdict} ${s.direction} ${s.display} (${s.symbol})`,
    `Strategy: ${s.family} ${s.family_name} · tier ${s.tier} · status ${s.strategy_status}`,
    `Entry: ${fmtPrice(s.entry)}`,
    `Stop loss: ${fmtPrice(s.stop)}`,
    `Take profit: ${fmtPrice(s.target)}`,
    `Calibrated p(TP first): ${s.probability == null ? "n/a" : s.probability.toFixed(3)} · expectancy ${fmtR(s.expectancy_r, 3)} after ${s.cost_r.toFixed(3)}R costs`,
    `Expires: ${fmtTime(s.expires_ts)}`,
    `Ledger record: ${s.opened_hash ?? "n/a"}`,
  ].join("\n");
}

export function SignalsTab({ version, focusId }: { version: number; focusId: string | null }) {
  const [tier, setTier] = useState<(typeof TIER_FILTERS)[number]>("ALL");
  const [selected, setSelected] = useState<string | null>(focusId);
  const [copied, setCopied] = useState(false);
  const active = useApi<ActiveSignalsResponse>("/api/signals/active", version);
  const history = useApi<SignalHistoryResponse>("/api/signals/history?limit=300", version);

  useEffect(() => { if (focusId) setSelected(focusId); }, [focusId]);

  const pass = (s: Signal) => tier === "ALL" || s.tier === tier;
  const qualified = (active.data?.qualified ?? []).filter(pass);
  const shadow = (active.data?.shadow ?? []).filter(pass);
  const past = (history.data?.signals ?? []).filter(pass);
  const all = [...qualified, ...shadow, ...past];
  const sel = all.find((s) => s.id === selected) ?? qualified[0] ?? shadow[0] ?? null;

  const levels = useMemo<Level[]>(() => (sel ? [
    { price: sel.entry, color: "#e2e8f0", title: "ENTRY" },
    { price: sel.stop, color: "#e5484d", title: "SL" },
    { price: sel.target, color: "#10b981", title: "TP" },
  ] : []), [sel]);

  const summary = useMemo(() => {
    const done = past.filter((s) => s.realized_r != null);
    const wins = done.filter((s) => s.state === "TP_HIT").length;
    const r = done.reduce((a, s) => a + (s.realized_r ?? 0), 0);
    return { n: done.length, wr: done.length ? wins / done.length : null, r };
  }, [past]);

  return (
    <div className="space-y-4">
      <ErrorNote error={active.error || history.error} />
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[11px] uppercase tracking-[0.14em] text-muted">R:R filter</span>
        {TIER_FILTERS.map((t) => (
          <button key={t} onClick={() => setTier(t)} className={`rounded border px-2.5 py-1 font-mono text-xs ${tier === t ? "border-emerald-500/60 bg-emerald-500/10 text-emerald-400" : "border-line bg-panel text-muted hover:text-slate-200"}`}>{t}</button>
        ))}
      </div>
      {active.data && !qualified.length && <NoTradeBanner message={active.data.message ?? ""} />}
      <div className="grid gap-4 xl:grid-cols-[2fr_3fr]">
        <div className="space-y-4">
          <Card title={`Qualified (${qualified.length})`}>
            <div className="space-y-2">
              {qualified.map((s) => <SignalRow key={s.id} s={s} onClick={() => setSelected(s.id)} />)}
              {!qualified.length && <Empty>Nothing passes all five gates right now.</Empty>}
            </div>
          </Card>
          <Card title={`Shadow — experimental, paper-tracked (${shadow.length})`}>
            <div className="space-y-2">
              {shadow.map((s) => <SignalRow key={s.id} s={s} onClick={() => setSelected(s.id)} />)}
              {!shadow.length && <Empty>No shadow signals open.</Empty>}
            </div>
          </Card>
        </div>
        <Card title={sel ? `${sel.display} · ${sel.tier} · ${sel.family_name}` : "Chart"} right={sel && (
          <button onClick={async () => { await copyText(tradeTicket(sel)); setCopied(true); setTimeout(() => setCopied(false), 1500); }}
            className="flex items-center gap-1 rounded border border-line bg-panel2 px-2 py-1 text-xs text-slate-200 hover:border-slate-500">
            {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? "Copied" : "Copy trade parameters"}
          </button>)}>
          {sel ? (
            <div className="space-y-3">
              <PriceChart symbol={sel.symbol} interval={sel.asset_class === "crypto" ? "15m" : "1h"} levels={levels} version={version} />
              <div className="grid grid-cols-2 gap-2 font-mono text-xs md:grid-cols-4">
                <div className="rounded border border-line bg-panel2 p-2"><div className="text-muted">entry</div><div className="text-slate-100">{fmtPrice(sel.entry)}</div></div>
                <div className="rounded border border-line bg-panel2 p-2"><div className="text-muted">stop</div><div className="text-crimson-400">{fmtPrice(sel.stop)}</div></div>
                <div className="rounded border border-line bg-panel2 p-2"><div className="text-muted">target</div><div className="text-emerald-400">{fmtPrice(sel.target)}</div></div>
                <div className="rounded border border-line bg-panel2 p-2"><div className="text-muted">state</div><Badge tone={stateTone(sel.state)}>{sel.state}</Badge> {sel.realized_r != null && <span>{fmtR(sel.realized_r, 2)}</span>}</div>
              </div>
              <div className="font-mono text-[11px] text-muted">
                p(TP first) {sel.probability?.toFixed(3) ?? "—"} · strategy calibrated WR {fmtPct(sel.calibrated_wr)} · <Badge tone={statusTone(sel.strategy_status)}>{sel.strategy_status}</Badge> · contradiction {sel.contradiction.toFixed(2)} · regime {sel.regime ?? "—"} · expires {fmtTime(sel.expires_ts)} · ledger {shortHash(sel.opened_hash, 16)}
              </div>
              <table className="w-full font-mono text-[11px]">
                <tbody>
                  {sel.stages.map((st) => (
                    <tr key={st.stage} className="border-t border-line">
                      <td className="py-1 pr-2">{st.passed ? <span className="text-emerald-400">PASS</span> : <span className="text-crimson-400">FAIL</span>}</td>
                      <td className="py-1 pr-2 text-slate-200">{st.stage}</td>
                      <td className="py-1 pr-2 tabular-nums">{st.value ?? "—"}</td>
                      <td className="py-1 pr-2 text-muted">{st.limit}</td>
                      <td className="py-1 text-muted">{st.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty>Select a signal to chart its entry, stop and target.</Empty>}
        </Card>
      </div>
      <Card title={`Resolved signals (${past.length})`} right={<span className="font-mono text-[11px] text-muted">{summary.n} resolved · WR {fmtPct(summary.wr)} · {fmtR(summary.r, 2)} total</span>}>
        {past.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="text-muted"><tr>{["opened", "verdict", "instrument", "dir", "tier", "family", "entry", "exit", "state", "R", "ledger"].map((h) => <th key={h} className="px-2 py-1.5 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {past.map((s) => (
                  <tr key={s.id} onClick={() => setSelected(s.id)} className="cursor-pointer border-t border-line hover:bg-panel2">
                    <td className="px-2 py-1">{fmtTime(s.created_ts)}</td>
                    <td className="px-2 py-1">{s.verdict}</td>
                    <td className="px-2 py-1 text-slate-200">{s.display}</td>
                    <td className={`px-2 py-1 ${s.direction === "LONG" ? "text-emerald-400" : "text-crimson-400"}`}>{s.direction}</td>
                    <td className="px-2 py-1">{s.tier}</td>
                    <td className="px-2 py-1">{s.family}</td>
                    <td className="px-2 py-1 tabular-nums">{fmtPrice(s.entry)}</td>
                    <td className="px-2 py-1 tabular-nums">{fmtPrice(s.exit_price)}</td>
                    <td className="px-2 py-1"><Badge tone={stateTone(s.state)}>{s.state}</Badge></td>
                    <td className={`px-2 py-1 tabular-nums ${(s.realized_r ?? 0) >= 0 ? "text-emerald-400" : "text-crimson-400"}`}>{fmtR(s.realized_r, 2)}</td>
                    <td className="px-2 py-1 text-muted">{shortHash(s.resolved_hash)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty>No resolved signals yet. Every opened signal is resolved on real bars and appended to the ledger.</Empty>}
      </Card>
    </div>
  );
}
