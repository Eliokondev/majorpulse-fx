// Web Audio multi-tone synthesiser: no audio files, works offline.
export type Cue = "chime" | "tp" | "sl" | "alert";

let ctx: AudioContext | null = null;
let enabled = (() => {
  try {
    return localStorage.getItem("strand.sound") !== "off";
  } catch {
    return true;
  }
})();

export function soundEnabled(): boolean {
  return enabled;
}

export function setSoundEnabled(on: boolean): void {
  enabled = on;
  try {
    localStorage.setItem("strand.sound", on ? "on" : "off");
  } catch {
    /* storage unavailable: keep the in-memory setting */
  }
  if (on) void audio()?.resume();
}

function audio(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  if (!ctx) ctx = new Ctor();
  return ctx;
}

function tone(ac: AudioContext, freq: number, start: number, dur: number, type: OscillatorType, gain: number): void {
  const osc = ac.createOscillator();
  const g = ac.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, start);
  g.gain.setValueAtTime(0.0001, start);
  g.gain.exponentialRampToValueAtTime(gain, start + 0.015);
  g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(g).connect(ac.destination);
  osc.start(start);
  osc.stop(start + dur + 0.05);
}

const SEQUENCES: Record<Cue, Array<[number, number, number, OscillatorType]>> = {
  // [frequency Hz, offset s, duration s, waveform]
  chime: [[880, 0, 0.35, "sine"], [1318.5, 0.12, 0.45, "sine"], [1760, 0.24, 0.6, "triangle"]],
  tp: [[523.25, 0, 0.18, "triangle"], [659.25, 0.12, 0.18, "triangle"], [783.99, 0.24, 0.18, "triangle"], [1046.5, 0.36, 0.5, "sine"]],
  sl: [[392, 0, 0.25, "sawtooth"], [311.13, 0.18, 0.3, "sawtooth"], [261.63, 0.36, 0.5, "sine"]],
  alert: [[987.77, 0, 0.12, "square"], [987.77, 0.2, 0.12, "square"], [987.77, 0.4, 0.12, "square"]],
};

export function play(cue: Cue): void {
  if (!enabled) return;
  const ac = audio();
  if (!ac) return;
  if (ac.state === "suspended") void ac.resume();
  const now = ac.currentTime + 0.02;
  for (const [f, off, dur, type] of SEQUENCES[cue]) tone(ac, f, now + off, dur, type, cue === "alert" ? 0.06 : 0.12);
}
