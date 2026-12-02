import { useState } from "react";
import { OctagonX, Play, RefreshCw, ScrollText } from "lucide-react";
import { ago, fmtNum, postAdmin, useApi } from "../utils/api";
import type { AdminAction, HealthResponse, ResearchResponse } from "../types/api";
import { Badge, Card, ErrorNote, feedTone, statusTone } from "./ui";

export function HealthAdminTab({ version }: { version: number }) {
  const health = useApi<HealthResponse>("/api/health", version);
  const research = useApi<ResearchResponse>("/api/research/strands", version);
  const [token, setToken] = useState(() => { try { return sessionStorage.getItem("strand.admin") ?? ""; } catch { return ""; } });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [armed, setArmed] = useState(false);
  const h = health.data;

  const act = async (action: AdminAction, family?: string) => {
    try {
      const r = await postAdmin({ action, family }, token || undefined);
      setMsg(`${r.detail}${r.ledger_seq ? ` (ledger #${r.ledger_seq})` : ""}`);
      setErr(r.ok ? null : r.detail);
      health.reload();
      research.reload();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
    setArmed(false);
  };

  return (
    <div className="space-y-4">
      <ErrorNote error={health.error || err} />
      {msg && <div className="rounded border border-sky-500/40 bg-sky-500/10 px-3 py-2 font-mono text-xs text-sky-300">{msg}</div>}
      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="Emergency kill switch">
          <p className="mb-3 text-xs text-muted">Blocks every new QUALIFIED signal at stage 5. Open signals keep resolving. Each change is written to the ledger.</p>
          {h?.kill_switch ? (
            <button onClick={() => act("kill_switch_off")} className="w-full rounded border border-emerald-500/60 bg-emerald-500/10 py-2.5 font-mono text-sm font-bold text-emerald-400">RELEASE KILL SWITCH</button>
          ) : armed ? (
            <div className="flex gap-2">
              <button onClick={() => act("kill_switch_on")} className="flex-1 rounded border border-crimson-500 bg-crimson-500/25 py-2.5 font-mono text-sm font-bold text-crimson-400">CONFIRM — HALT</button>
              <button onClick={() => setArmed(false)} className="rounded border border-line px-3 text-xs text-muted">cancel</button>
            </div>
          ) : (
            <button onClick={() => setArmed(true)} className="flex w-full items-center justify-center gap-2 rounded border border-crimson-500/60 bg-crimson-500/10 py-2.5 font-mono text-sm font-bold text-crimson-400"><OctagonX size={16} /> ENGAGE KILL SWITCH</button>
          )}
          <div className="mt-3 flex gap-2">
            <button onClick={() => act("scan_now")} className="flex flex-1 items-center justify-center gap-1.5 rounded border border-line bg-panel2 py-1.5 text-xs text-slate-200"><Play size={13} /> Scan now</button>
            <button onClick={() => act("briefing_now")} className="flex flex-1 items-center justify-center gap-1.5 rounded border border-line bg-panel2 py-1.5 text-xs text-slate-200"><ScrollText size={13} /> Write briefing now</button>
          </div>
          <label className="mt-3 block text-[11px] text-muted">Admin token (only if STRAND_ADMIN_TOKEN is set)
            <input type="password" value={token} onChange={(e) => { setToken(e.target.value); try { sessionStorage.setItem("strand.admin", e.target.value); } catch { /* ignore */ } }}
              className="mt-1 w-full rounded border border-line bg-panel2 px-2 py-1 font-mono text-xs text-slate-200" /></label>
        </Card>
        <Card title="Scheduler & system" right={<button onClick={health.reload} className="text-muted hover:text-slate-200"><RefreshCw size={14} /></button>}>
          <div className="space-y-1.5 font-mono text-[11px]">
            <div>server <span className="text-slate-200">{h?.server_time}</span></div>
            <div>started <span className="text-slate-200">{h?.started_at}</span></div>
            <div>scheduler {h?.scheduler_running ? <Badge tone="good">running</Badge> : <Badge tone="bad">stopped</Badge>}</div>
            <div>models <span className="text-slate-200">{h?.models_loaded.join(", ") || "none"}</span></div>
            <div>audit <span className="text-slate-200">{h?.audit_run_id ?? "none"}</span> <span className="text-muted">{h?.audit_generated_at}</span></div>
            <div>ledger <span className="text-slate-200">{h?.ledger_length}</span> records</div>
            {h?.jobs.map((j) => (
              <div key={j.id} className="rounded border border-line bg-panel2 p-2">
                <div className="text-slate-200">{j.id} · {j.runs} runs</div>
                <div className="text-muted">last {j.last_run ?? "—"} ({fmtNum(j.last_duration_s, 1)}s) · next {j.next_run ?? "—"}</div>
                {j.last_error && <div className="text-crimson-400">{j.last_error}</div>}
              </div>
            ))}
          </div>
        </Card>
        <Card title="Strategy toggles">
          <div className="space-y-1.5">
            {research.data?.families.map((f) => {
              const disabled = h?.disabled_strategies.includes(f.code);
              const statuses = research.data?.strategies.filter((s) => s.family === f.code) ?? [];
              return (
                <div key={f.code} className="flex items-center justify-between gap-2 rounded border border-line bg-panel2 px-2.5 py-1.5">
                  <div>
                    <div className="text-xs text-slate-200">{f.code} {f.name}</div>
                    <div className="flex gap-1">{statuses.map((s) => <Badge key={s.tier} tone={statusTone(s.status)}>{s.tier} {s.status.slice(0, 4)}</Badge>)}</div>
                  </div>
                  <button onClick={() => act(disabled ? "enable_strategy" : "disable_strategy", f.code)}
                    className={`rounded px-2.5 py-1 font-mono text-[11px] font-bold ${disabled ? "border border-crimson-500/50 text-crimson-400" : "border border-emerald-500/50 text-emerald-400"}`}>
                    {disabled ? "OFF" : "ON"}
                  </button>
                </div>
              );
            })}
          </div>
        </Card>
      </div>
      <Card title="Feed latency & freshness">
        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="text-muted"><tr>{["instrument", "interval", "status", "last closed bar", "open-market age", "limit (2.5×)", "market"].map((x) => <th key={x} className="px-2 py-1.5 font-medium">{x}</th>)}</tr></thead>
            <tbody>
              {h?.feeds.map((f) => (
                <tr key={f.symbol} className="border-t border-line">
                  <td className="px-2 py-1 text-slate-200">{f.symbol}</td>
                  <td className="px-2">{f.interval}</td>
                  <td className="px-2"><Badge tone={feedTone(f.status)}>{f.status}</Badge></td>
                  <td className="px-2">{ago(f.last_close_ts)}</td>
                  <td className="px-2 tabular-nums">{f.age_open_seconds == null ? "—" : `${Math.round(f.age_open_seconds / 60)} min`}</td>
                  <td className="px-2 tabular-nums">{f.limit_seconds == null ? "—" : `${Math.round(f.limit_seconds / 60)} min`}</td>
                  <td className="px-2">{f.market_open ? "open" : "closed"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
