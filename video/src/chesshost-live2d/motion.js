// Host motion. Everything here is a pure function of time, so any frame renders the same in any tab, in any order.
const TAU = Math.PI * 2;
const clamp01 = (x) => Math.min(1, Math.max(0, x));
const smooth = (x) => { const c = clamp01(x); return c * c * (3 - 2 * c); };

function rng(seed) { // mulberry32
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

// blink times for a clip, fixed by the seed: one every 2.4 to 5.6 s, sometimes a double
export function blinkSchedule(seconds, seed = 7) {
  const r = rng(seed), out = [];
  for (let t = 1.2 + r() * 1.5; t < seconds; t += 2.4 + r() * 3.2) { out.push(t); if (r() < 0.18) out.push(t + 0.28); }
  return out;
}
export function blinkAt(t, schedule) {
  let v = 0;
  for (const b of schedule) { const d = t - b; if (d > -0.07 && d < 0.13) v = Math.max(v, d < 0 ? smooth((d + 0.07) / 0.07) : 1 - smooth(d / 0.13)); }
  return v;
}

// expression cues: [{ t, expr: "smile" | "thinking", dur }] -> weight 0..1 with a soft in and out
export function cueWeight(t, cues, expr) {
  let v = 0;
  for (const c of cues) if (c.expr === expr) v = Math.max(v, smooth((t - c.t) / 0.35) * smooth((c.t + c.dur - t) / 0.45));
  return v;
}

// loudness around t, averaged over about a third of a second: drives the small speaking nod
function energyAt(open, f) {
  let s = 0, n = 0;
  for (let i = f - 5; i <= f + 4; i++) { s += open[Math.max(0, Math.min(open.length - 1, i))] || 0; n++; }
  return s / n;
}

// the whole pose at one frame, as plain numbers (radians, 0..1 weights)
export function poseAt(frame, fps, { lip, open, cues, blinks }) {
  const t = frame / fps, f = Math.max(0, Math.min(lip.length - 1, Math.round(frame)));
  const smile = cueWeight(t, cues, "smile"), think = cueWeight(t, cues, "thinking");
  const talk = energyAt(open, f), breath = Math.sin(TAU * t / 3.8);
  const yaw = 0.05 * Math.sin(TAU * t / 7.3) + 0.025 * Math.sin(TAU * t / 2.9 + 1) + 0.2 * think;
  const pitch = 0.03 * Math.sin(TAU * t / 5.1 + 0.6) + 0.045 * talk * Math.sin(TAU * t / 0.9) - 0.06 * think + 0.02 * smile;
  const roll = 0.02 * Math.sin(TAU * t / 6.1 + 2) + 0.11 * think - 0.03 * smile;
  const [aa, ih, ou, ee, oh] = lip[f] || [0, 0, 0, 0, 0];
  return {
    head: [pitch * 0.65, yaw * 0.65, roll * 0.65], neck: [pitch * 0.35, yaw * 0.35, roll * 0.35],
    chest: [0.012 * breath, yaw * 0.25, 0], spine: [0.008 * breath, yaw * 0.15, 0.01 * Math.sin(TAU * t / 9)],
    shoulderLift: 0.012 * breath,
    // eyes stay near the camera while the head drifts; thinking looks up and away
    gaze: { yaw: (-yaw * 0.6 + 0.28 * think) * 57.3, pitch: (pitch * 0.5 + 0.22 * think) * 57.3 },
    mouth: { aa, ih, ou, ee, oh },
    smile, think,
    blink: blinkAt(t, blinks) * (1 - 0.5 * smile),
  };
}
