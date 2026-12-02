import { useState } from "react";
import { Activity, BookLock, Download, FlaskConical, Gauge, Radar, Settings2, Signal, Volume2, VolumeX, X } from "lucide-react";
import type { InstallState, LiveStream } from "../hooks/useLiveStream";
import { setSoundEnabled, soundEnabled, play } from "../utils/sound";
import { ago } from "../utils/api";

export type TabId = "overview" | "signals" | "scanner" | "ledger" | "forensic" | "research" | "health";

export const TABS: { id: TabId; label: string; icon: typeof Activity }[] = [
  { id: "overview", label: "Command Overview", icon: Gauge },
  { id: "signals", label: "Live Signal Terminal", icon: Signal },
  { id: "scanner", label: "9-Engine Scanner", icon: Radar },
  { id: "ledger", label: "SHA-256 Ledger", icon: BookLock },
  { id: "forensic", label: "Forensic R:R Lab", icon: FlaskConical },
  { id: "research", label: "Strands & Briefings", icon: Activity },
  { id: "health", label: "Health & Admin", icon: Settings2 },
];

export function Navbar({ tab, onTab, live, install, killSwitch }: {
  tab: TabId; onTab: (t: TabId) => void; live: LiveStream; install: InstallState; killSwitch: boolean;
}) {
  const [sound, setSound] = useState(soundEnabled());
  const [help, setHelp] = useState(false);
  const beatFresh = live.lastBeat != null && Date.now() - live.lastBeat < 45_000;

  const onInstall = async () => {
    if (install.canPrompt) {
      const r = await install.promptInstall();
      if (r === "unavailable") setHelp(true);
    } else {
      setHelp(true);
    }
  };

  return (
    <nav className="sticky top-0 z-20 border-b border-line bg-obsidian/95 backdrop-blur">
      <div className="mx-auto flex max-w-[1600px] items-center gap-4 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <svg viewBox="0 0 64 64" className="h-7 w-7" aria-hidden>
            <rect width="64" height="64" rx="14" fill="#0f1524" />
            <path d="M14 44 L26 30 L34 37 L50 18" stroke="#34d399" strokeWidth="6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="50" cy="18" r="4" fill="#fbbf24" />
          </svg>
          <div className="leading-tight">
            <div className="font-mono text-sm font-bold tracking-[0.2em] text-slate-100">STRAND DESK</div>
            <div className="text-[9px] uppercase tracking-[0.25em] text-muted">validated signal terminal</div>
          </div>
        </div>
        <div className="ml-2 flex items-center gap-1.5 font-mono text-[11px]" title={`stream: ${live.mode}`}>
          <span className={`relative inline-flex h-2.5 w-2.5 rounded-full ${live.connected && beatFresh ? "bg-emerald-400" : live.connected ? "bg-amber-400" : "bg-crimson-500"}`}>
            {live.connected && beatFresh && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />}
          </span>
          <span className="text-muted">{live.connected ? `${live.mode.toUpperCase()} · ${ago(live.lastBeat)}` : "OFFLINE"}</span>
        </div>
        {killSwitch && <span className="rounded border border-crimson-500/60 bg-crimson-500/15 px-2 py-0.5 font-mono text-[10px] font-bold text-crimson-400">KILL SWITCH ON</span>}
        <div className="ml-auto flex items-center gap-2">
          <button
            onClick={() => { const n = !sound; setSoundEnabled(n); setSound(n); if (n) play("chime"); }}
            className="rounded border border-line bg-panel p-1.5 text-muted hover:text-slate-100" title={sound ? "Sound on" : "Sound off"}>
            {sound ? <Volume2 size={16} /> : <VolumeX size={16} />}
          </button>
          {!install.installed && (
            <button onClick={onInstall} className="flex items-center gap-1.5 rounded border border-emerald-500/50 bg-emerald-500/10 px-2.5 py-1.5 text-xs font-semibold text-emerald-400 hover:bg-emerald-500/20">
              <Download size={14} /> Install App
            </button>
          )}
        </div>
      </div>
      <div className="mx-auto flex max-w-[1600px] gap-1 overflow-x-auto px-3 pb-2">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} onClick={() => onTab(id)}
            className={`flex shrink-0 items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition ${tab === id ? "bg-panel2 text-slate-100 ring-1 ring-line" : "text-muted hover:text-slate-200"}`}>
            <Icon size={14} /> {label}
          </button>
        ))}
      </div>
      {help && (
        <div className="fixed inset-0 z-30 flex items-center justify-center bg-black/60 p-4" onClick={() => setHelp(false)}>
          <div className="max-w-md rounded-lg border border-line bg-panel p-5 text-sm text-slate-200" onClick={(e) => e.stopPropagation()}>
            <div className="mb-3 flex items-center justify-between">
              <h3 className="font-semibold">Install STRAND DESK</h3>
              <button onClick={() => setHelp(false)} className="text-muted hover:text-slate-100"><X size={16} /></button>
            </div>
            {install.isIos ? (
              <ol className="list-decimal space-y-1 pl-5 text-muted">
                <li>Open this page in <b className="text-slate-200">Safari</b>.</li>
                <li>Tap the <b className="text-slate-200">Share</b> button.</li>
                <li>Choose <b className="text-slate-200">Add to Home Screen</b>.</li>
              </ol>
            ) : (
              <ul className="list-disc space-y-1 pl-5 text-muted">
                <li><b className="text-slate-200">Chrome / Edge:</b> use the install icon in the address bar, or menu → Install STRAND DESK.</li>
                <li><b className="text-slate-200">Safari (macOS):</b> File → Add to Dock.</li>
                <li><b className="text-slate-200">Firefox:</b> no PWA install; use the Electron desktop app (<code>desktop/</code>).</li>
                <li>The browser only offers install on <code>http://localhost</code> or HTTPS.</li>
              </ul>
            )}
          </div>
        </div>
      )}
    </nav>
  );
}
