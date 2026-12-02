import { Fragment, useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { fmtTime, getJson, useApi } from "../utils/api";
import type { LedgerRecordsResponse, LedgerVerifyResponse } from "../types/api";
import { Badge, Card, Empty, ErrorNote } from "./ui";

const KINDS = ["ALL", "SIGNAL_OPENED", "SIGNAL_RESOLVED", "SCAN", "BRIEFING", "ADMIN_ACTION", "AUDIT_ATTACHED"];

export function LedgerTab({ version }: { version: number }) {
  const [kind, setKind] = useState("ALL");
  const [open, setOpen] = useState<number | null>(null);
  const [verify, setVerify] = useState<LedgerVerifyResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const recs = useApi<LedgerRecordsResponse>(`/api/ledger/records?limit=500${kind === "ALL" ? "" : `&kind=${kind}`}`, version);

  const runVerify = async () => {
    setBusy(true);
    try {
      setVerify(await getJson<LedgerVerifyResponse>("/api/ledger/verify"));
      setErr(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <ErrorNote error={recs.error || err} />
      <Card title="Chain integrity" right={
        <button onClick={runVerify} disabled={busy} className="rounded border border-emerald-500/50 bg-emerald-500/10 px-3 py-1 text-xs font-semibold text-emerald-400 hover:bg-emerald-500/20 disabled:opacity-50">
          {busy ? "Verifying…" : "Verify SHA-256 chain"}
        </button>}>
        {verify ? (
          <div className={`flex items-start gap-3 rounded border px-3 py-2 font-mono text-xs ${verify.ok ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400" : "border-crimson-500/40 bg-crimson-500/10 text-crimson-400"}`}>
            {verify.ok ? <ShieldCheck size={18} /> : <ShieldAlert size={18} />}
            <div>
              <div className="font-bold">{verify.ok ? `CHAIN VERIFIED — ${verify.length} records recomputed` : `CHAIN BROKEN at record #${verify.first_bad_seq}: ${verify.problem}`}</div>
              <div className="mt-0.5 break-all text-muted">head {verify.head_hash} · {verify.checked_ms} ms</div>
            </div>
          </div>
        ) : (
          <p className="text-sm text-muted">
            Each record stores the previous record's hash and <code className="text-slate-300">sha256(canonical_json + prev_hash)</code>.
            SQLite triggers refuse UPDATE and DELETE; verification recomputes every hash from the stored contents.
          </p>
        )}
      </Card>
      <Card title={`Records (${recs.data?.total ?? 0} total, newest first)`} right={
        <select value={kind} onChange={(e) => setKind(e.target.value)} className="rounded border border-line bg-panel2 px-2 py-1 font-mono text-[11px] text-slate-200">
          {KINDS.map((k) => <option key={k}>{k}</option>)}
        </select>}>
        {recs.data?.records.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="text-muted"><tr>{["#", "time", "kind", "ref", "prev_hash", "record_hash"].map((h) => <th key={h} className="px-2 py-1.5 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {recs.data.records.map((r) => (
                  <Fragment key={r.seq}>
                    <tr onClick={() => setOpen(open === r.seq ? null : r.seq)} className="cursor-pointer border-t border-line hover:bg-panel2">
                      <td className="px-2 py-1 tabular-nums text-slate-200">{r.seq}</td>
                      <td className="whitespace-nowrap px-2 py-1">{fmtTime(r.ts)}</td>
                      <td className="px-2 py-1"><Badge tone={r.kind === "SIGNAL_OPENED" ? "good" : r.kind === "SIGNAL_RESOLVED" ? "info" : r.kind === "ADMIN_ACTION" ? "warn" : "muted"}>{r.kind}</Badge></td>
                      <td className="max-w-[18rem] truncate px-2 py-1 text-slate-300">{r.ref ?? "—"}</td>
                      <td className="px-2 py-1 text-muted">{r.prev_hash.slice(0, 12)}…</td>
                      <td className="px-2 py-1 text-emerald-400/80">{r.record_hash.slice(0, 16)}…</td>
                    </tr>
                    {open === r.seq && (
                      <tr className="bg-panel2/60"><td colSpan={6} className="px-3 py-2">
                        <div className="mb-1 break-all text-muted">record_hash {r.record_hash}<br />prev_hash {r.prev_hash}</div>
                        <pre className="max-h-80 overflow-auto whitespace-pre-wrap text-slate-300">{JSON.stringify(r.payload, null, 2)}</pre>
                      </td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty>The ledger is empty until the backend's first scan.</Empty>}
      </Card>
    </div>
  );
}
