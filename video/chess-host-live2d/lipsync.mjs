// Offline lip-sync: narration PCM (mono s16) -> one row of mouth weights [aa, ih, ou, ee, oh] per video frame.
// Two vowel sources, same openness (loudness) envelope:
//   "audio": a crude formant guess from the spectrum of each frame (no text needed)
//   "words": vowel letters of each timed word spread over that word's span (needs word timings, which narrate.py gives)
// The result is plain data, so the renderer reads frame N without knowing frame N-1.
export const VOWELS = ["aa", "ih", "ou", "ee", "oh"];

function fftMag(re) { // in-place radix-2, returns magnitudes of the first half
  const n = re.length, im = new Float64Array(n);
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { const t = re[i]; re[i] = re[j]; re[j] = t; }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = (-2 * Math.PI) / len;
    for (let i = 0; i < n; i += len) for (let k = 0; k < len / 2; k++) {
      const c = Math.cos(ang * k), s = Math.sin(ang * k), a = i + k, b = a + len / 2;
      const xr = re[b] * c - im[b] * s, xi = re[b] * s + im[b] * c;
      re[b] = re[a] - xr; im[b] = im[a] - xi; re[a] += xr; im[a] += xi;
    }
  }
  const mag = new Float64Array(n / 2);
  for (let i = 0; i < n / 2; i++) mag[i] = Math.hypot(re[i], im[i]);
  return mag;
}

const centroid = (mag, hz, lo, hi) => {
  let num = 0, den = 0;
  for (let i = Math.ceil(lo / hz); i <= Math.floor(hi / hz); i++) { num += mag[i] * mag[i] * i * hz; den += mag[i] * mag[i]; }
  return den ? num / den : 0;
};

// spectrum -> vowel index. F1 height opens the jaw (aa), F2 height spreads the lips (ee/ih), low F2 rounds them (ou/oh)
function vowelFromSpectrum(mag, hz) {
  const f1 = centroid(mag, hz, 250, 1000), f2 = centroid(mag, hz, 1000, 3000);
  if (f1 > 640) return 0;
  if (f1 > 470) return f2 > 1750 ? 3 : 4;
  if (f2 > 2050) return 3;
  if (f2 < 1450) return 2;
  return 1;
}

// spelling -> vowel slots for one word; null marks a lips-closed consonant (b, m, p), -1 any other consonant
const GROUPS = [
  [/^(ee|ea|ie|ey)/, 3], [/^(oo|ou|ew|ue)/, 2], [/^(oa|ow|aw|au|or)/, 4], [/^(ai|ay|ei)/, 3], [/^(igh|ar|ah)/, 0],
  [/^a/, 0], [/^e/, 1], [/^i/, 1], [/^o/, 4], [/^u/, 2], [/^y/, 3],
];
export function wordShapes(word) {
  let w = word.toLowerCase().replace(/[^a-z]/g, "");
  if (w.length > 3) w = w.replace(/e$/, ""); // silent final e
  const out = [];
  while (w.length) {
    const g = GROUPS.find(([re]) => re.test(w));
    if (g) { out.push(g[1]); w = w.slice(w.match(g[0])[0].length); continue; }
    const c = /[bmp]/.test(w[0]) ? null : -1;
    if (out[out.length - 1] !== c) out.push(c);
    w = w.slice(1);
  }
  return out;
}

export function lipsync(pcm, sr, fps, words = [], mode = "words", jaw = 0.35) {
  const nFrames = Math.ceil((pcm.length / sr) * fps), N = 1024, hz = sr / N;
  const rms = new Float64Array(nFrames), vow = new Int8Array(nFrames);
  for (let f = 0; f < nFrames; f++) {
    const mid = Math.round(((f + 0.5) / fps) * sr), buf = new Float64Array(N);
    let sum = 0;
    for (let i = 0; i < N; i++) {
      const v = (pcm[mid - N / 2 + i] || 0) / 32768;
      sum += v * v;
      buf[i] = v * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (N - 1)));
    }
    rms[f] = Math.sqrt(sum / N);
    vow[f] = vowelFromSpectrum(fftMag(buf), hz);
  }
  const sorted = [...rms].sort((a, b) => a - b), top = sorted[Math.floor(sorted.length * 0.95)] || 1;
  const gate = top * 0.06;
  const open = Array.from(rms, (r) => Math.min(1, Math.max(0, (r - gate) / (top - gate)) ** 0.6));
  // word mode: each vowel slot of a word owns an equal share of the word's time; consonants pull the mouth mostly shut
  const scale = new Float64Array(nFrames).fill(1);
  if (mode === "words") for (const w of words) {
    const shapes = wordShapes(w.word);
    if (!shapes.length) continue;
    const a = Math.floor(w.start * fps), b = Math.max(a + 1, Math.ceil(w.end * fps));
    for (let f = a; f < b && f < nFrames; f++) {
      const s = shapes[Math.min(shapes.length - 1, Math.floor(((f - a) / (b - a)) * shapes.length))];
      if (s === null) scale[f] = 0.05;
      else if (s === -1) scale[f] = 0.45; // keep the spectral guess for the shape, just narrower
      else vow[f] = s;
    }
  }
  // attack fast, release slower, so the mouth snaps open and eases shut; forward pass over precomputed data
  const cur = [0, 0, 0, 0, 0], frames = [];
  for (let f = 0; f < nFrames; f++) {
    const row = cur.map((c, v) => {
      const target = vow[f] === v ? open[f] * scale[f] : 0;
      return (cur[v] = c + (target - c) * (target > c ? 0.65 : 0.4));
    });
    // jaw floor: ih and ee barely part the lips on a VRoid face, so every vowel carries some aa (jaw drop) with it
    row[0] = Math.min(1, row[0] + jaw * (row[1] + row[3]) + jaw * 0.5 * (row[2] + row[4]));
    frames.push(row.map((x) => Math.round(x * 1000) / 1000));
  }
  return { frames, open: open.map((x) => Math.round(x * 1000) / 1000), vow: Array.from(vow), scale: Array.from(scale) };
}
