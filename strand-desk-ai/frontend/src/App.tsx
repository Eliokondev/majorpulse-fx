import { useState } from "react";
import { Navbar, type TabId } from "./components/Navbar";
import { OverviewTab } from "./components/OverviewTab";
import { SignalsTab } from "./components/SignalsTab";
import { ScannerTab } from "./components/ScannerTab";
import { LedgerTab } from "./components/LedgerTab";
import { ForensicTab } from "./components/ForensicTab";
import { ResearchTab } from "./components/ResearchTab";
import { HealthAdminTab } from "./components/HealthAdminTab";
import { useInstallPrompt, useLiveStream } from "./hooks/useLiveStream";
import { useApi } from "./utils/api";
import type { HealthResponse } from "./types/api";

export default function App() {
  const [tab, setTab] = useState<TabId>(() => (location.hash.slice(1) as TabId) || "overview");
  const [focus, setFocus] = useState<string | null>(null);
  const live = useLiveStream();
  const install = useInstallPrompt();
  const health = useApi<HealthResponse>("/api/health", live.version);

  const go = (t: TabId) => {
    setTab(t);
    history.replaceState(null, "", `#${t}`);
  };
  const v = live.version;

  return (
    <div className="min-h-screen bg-obsidian font-sans text-slate-200">
      <Navbar tab={tab} onTab={go} live={live} install={install} killSwitch={health.data?.kill_switch ?? false} />
      <main className="mx-auto max-w-[1600px] px-4 py-4">
        {health.error && !health.data && (
          <div className="mb-4 rounded border border-crimson-500/40 bg-crimson-500/10 px-4 py-3 font-mono text-xs text-crimson-400">
            Backend unreachable ({health.error}). Start it with ./start.sh (or start.bat), then reload.
          </div>
        )}
        {tab === "overview" && <OverviewTab version={v} onOpenSignal={(id) => { setFocus(id); go("signals"); }} />}
        {tab === "signals" && <SignalsTab version={v} focusId={focus} />}
        {tab === "scanner" && <ScannerTab version={v} />}
        {tab === "ledger" && <LedgerTab version={v} />}
        {tab === "forensic" && <ForensicTab version={v} />}
        {tab === "research" && <ResearchTab version={v} />}
        {tab === "health" && <HealthAdminTab version={v} />}
      </main>
      <footer className="mx-auto max-w-[1600px] px-4 pb-6 font-mono text-[10px] text-muted">
        Backtested statistics are walk-forward out of sample on stored market data; only the SHA-256 ledger is prospective evidence. Not investment advice.
      </footer>
    </div>
  );
}
