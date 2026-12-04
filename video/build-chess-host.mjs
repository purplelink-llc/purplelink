// node build-chess-host.mjs [--vrm <file.vrm>] [--only ChessHostWide,ChessHostTall] [--stills 1,4.2] [--lip words|audio]
//                           [--spring 20] [--jaw 0.35] [--concurrency 4] [--out <dir>] [--skip-narrate]
// Chess host spike: a VRM character (three-vrm) lip-synced to local narration and composited in Remotion.
// The model is read from outside the repo and staged into video/.cache (git-ignored). Never commit a .vrm or .vroid.
// Narration: narrate.py with ElevenLabs switched off, so it is Kokoro (or edge-tts if Kokoro is missing).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { lipsync } from "./chess-host/lipsync.mjs";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const flag = (n) => args.includes(`--${n}`);
const PY = fs.existsSync("/Library/Frameworks/Python.framework/Versions/3.12/bin/python3") ? "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" : "python3";
const VRM = path.resolve(opt("vrm", path.join(os.homedir(), ".purplelink/chess-host/sample-vrm/VRM1_Constraint_Twist_Sample.vrm")));
const OUT = path.resolve(opt("out", path.join(ROOT, "out", "chess-host-spike")));
const FPS = 30, SR = 16000, GAP = 0.4, LEAD = 0.5, TAIL = 0.9;
const GL = { gl: "angle" }; // macOS: ANGLE (Metal) gives Chromium a real GPU context
const log = [];
const say = (m) => { console.log(m); log.push(m); };
const secs = (t) => (Date.now() - t) / 1000;

if (!fs.existsSync(VRM)) { console.error(`no VRM at ${VRM}`); process.exit(2); }
const pub = path.join(ROOT, ".cache", "public-chess-host");
const ignored = (p) => { try { execFileSync("git", ["check-ignore", "-q", p], { cwd: ROOT }); return true; } catch { return false; } };
if (!ignored(path.join(pub, "chess-host", "host.vrm")) || (VRM.startsWith(path.resolve(ROOT, "..")) && !ignored(VRM))) {
  console.error("refusing: the VRM or its staging folder is not git-ignored"); process.exit(2);
}

// 1. narration (per scene mp3 + word timings)
const sbPath = path.join(ROOT, "chess-host", "storyboard.json");
const sb = JSON.parse(fs.readFileSync(sbPath, "utf8"));
if (!flag("skip-narrate")) execFileSync(PY, [path.join(ROOT, "narrate.py"), sbPath], { stdio: "inherit", env: { ...process.env, ELEVENLABS_DISABLE: "1" } });
const timing = JSON.parse(fs.readFileSync(path.join(ROOT, ".cache", sb.id, "timing.json"), "utf8"));
say(`narration engines: ${[...new Set(timing.scenes.map((s) => s.engine))].join(", ")}`);

// 2. one PCM track: lead-in, scenes with a gap between, tail; word and cue times shifted to match
// (analysis runs at 16 kHz; the audio track itself is written at 44.1 kHz so the voice is not dulled)
const OUT_SR = 44100, decode = (file, sr) => {
  const raw = execFileSync("ffmpeg", ["-loglevel", "error", "-i", file, "-ac", "1", "-ar", String(sr), "-f", "s16le", "-"], { maxBuffer: 1 << 28 });
  return new Int16Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength));
};
const join = (parts) => { const all = new Int16Array(parts.reduce((n, c) => n + c.length, 0)); let o = 0; for (const c of parts) { all.set(c, o); o += c.length; } return all; };
const sil = (s, sr) => new Int16Array(Math.round(s * sr));
const chunks = [sil(LEAD, SR)], hi = [sil(LEAD, OUT_SR)], words = [], cues = [];
let at = LEAD;
for (const sc of timing.scenes) {
  const mp3 = path.join(ROOT, ".cache", sb.id, "audio", `scene-${sc.index}.mp3`);
  const pcm = decode(mp3, SR);
  for (const w of sc.words) words.push({ word: w.word, start: w.start + at, end: w.end + at });
  for (const c of sb.scenes[sc.index].cues || []) cues.push({ t: c.at + at, expr: c.expr, dur: c.dur });
  chunks.push(pcm, sil(GAP, SR));
  const full = new Int16Array(Math.round((pcm.length / SR) * OUT_SR)); // same length as the analysis copy, to the sample
  full.set(decode(mp3, OUT_SR).subarray(0, full.length));
  hi.push(full, sil(GAP, OUT_SR));
  at += pcm.length / SR + GAP;
}
chunks.push(sil(TAIL, SR)); hi.push(sil(TAIL, OUT_SR));
const pcm = join(chunks), track44 = join(hi);
const seconds = pcm.length / SR;

// 3. lip-sync track
const mode = opt("lip", "words");
let t = Date.now();
const { frames: lip, open } = lipsync(pcm, SR, FPS, words, mode, Number(opt("jaw", 0.35)));
say(`lip-sync (${mode}): ${lip.length} frames from ${seconds.toFixed(1)}s of audio in ${secs(t).toFixed(2)}s; audio track ${(track44.length / OUT_SR).toFixed(2)}s at ${OUT_SR} Hz`);
const track = { lip, open, cues, words, frames: lip.length };

// 4. stage public files (ignored cache), bundle the spike's own entry
fs.rmSync(path.join(ROOT, ".cache", "public-chess-host"), { recursive: true, force: true });
fs.mkdirSync(path.join(pub, "chess-host"), { recursive: true });
fs.copyFileSync(VRM, path.join(pub, "chess-host", "host.vrm"));
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "s16le", "-ar", String(OUT_SR), "-ac", "1", "-i", "-", path.join(pub, "chess-host", "narration.wav")], { input: Buffer.from(track44.buffer) });
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, "track.json"), JSON.stringify(track));
t = Date.now();
const serveUrl = await bundle({ entryPoint: path.join(ROOT, "src", "chesshost", "index.jsx"), publicDir: pub });
say(`bundle: ${secs(t).toFixed(1)}s`);

// 5. render
const inputProps = { track, spring: Number(opt("spring", 20)) };
const conc = Number(opt("concurrency", 4));
let metaSeen = false;
const onBrowserLog = (l) => {
  if (l.text.startsWith("CHESSHOST_META") && !metaSeen) { metaSeen = true; say(l.text); }
  else if (l.type === "error" || l.text.startsWith("CHESSHOST")) console.error(l.text);
};
for (const id of opt("only", "ChessHostWide,ChessHostTall,HostOnlyWide,HostOnlyTall").split(",")) {
  const comp = await selectComposition({ serveUrl, id, inputProps, chromiumOptions: GL });
  const stills = opt("stills", "");
  if (stills) {
    for (const s of stills.split(",")) {
      await renderStill({ composition: comp, serveUrl, output: path.join(OUT, "stills", `${id}-${Number(s).toFixed(2).padStart(5, "0")}.png`), inputProps, frame: Math.round(Number(s) * FPS), chromiumOptions: GL, timeoutInMilliseconds: 120000, onBrowserLog, logLevel: "error" });
    }
    say(`${id}: stills ${stills}`);
    continue;
  }
  t = Date.now();
  const file = path.join(OUT, `${id}.mp4`);
  await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 17, outputLocation: file, audioCodec: "aac", inputProps, concurrency: conc, chromiumOptions: GL, timeoutInMilliseconds: 120000, onBrowserLog, logLevel: "error" });
  const s = secs(t), clip = comp.durationInFrames / FPS;
  say(`${id}: ${comp.durationInFrames} frames in ${s.toFixed(1)}s = ${(comp.durationInFrames / s).toFixed(1)} fps, ${(s / clip * 60).toFixed(0)}s of render per minute of video (concurrency ${conc}, spring ${inputProps.spring})`);
}
fs.appendFileSync(path.join(OUT, "run-log.txt"), `--- ${new Date().toISOString()} ${args.join(" ")}\n${log.join("\n")}\n`);
