// node build-chess-host-live2d.mjs [--l2d <dir>] [--only L2dBoardWide,...] [--lip vowel|loud] [--stills 1,4.2]
//                                  [--concurrency 4] [--out <dir>] [--skip-narrate] [--suffix -loud]
// Live2D host spike: a Cubism 5 sample model (Haru) lip-synced to local narration and composited in Remotion.
// Cubism Core and the model are read from a folder OUTSIDE the repo (default ~/.purplelink/chess-host/live2d) and staged
// into video/.cache (git-ignored). Never commit live2dcubismcore*.js, a .moc3 or a model texture. Sample models are
// evaluation-only, so clips from this script stay private (video/out is git-ignored). Layout of the source folder:
//   <dir>/sdk/CubismSdkForWeb-*/Core/live2dcubismcore.min.js   (download from live2d.com, needs the licence click)
//   <dir>/haru/runtime/haru.model3.json ...                    (Live2D's free sample "Haru")
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { pathToFileURL } from "node:url";
import { lipsync } from "./chess-host-live2d/lipsync.mjs";
import { blinkSchedule } from "./src/chesshost-live2d/motion.js";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const flag = (n) => args.includes(`--${n}`);
const PY = fs.existsSync("/Library/Frameworks/Python.framework/Versions/3.12/bin/python3") ? "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" : "python3";
const L2D = path.resolve(opt("l2d", path.join(os.homedir(), ".purplelink/chess-host/live2d")));
const OUT = path.resolve(opt("out", path.join(ROOT, "out", "chess-host-live2d-spike")));
const FPS = 30, SR = 16000, GAP = 0.4, LEAD = 0.5, TAIL = 0.9, OUT_SR = 44100;
const GL = { gl: "angle" };
const log = [];
const say = (m) => { console.log(m); log.push(m); };
const secs = (t) => (Date.now() - t) / 1000;

const sdk = fs.existsSync(path.join(L2D, "sdk")) ? fs.readdirSync(path.join(L2D, "sdk")).find((d) => d.startsWith("CubismSdkForWeb")) : null;
const core = sdk && path.join(L2D, "sdk", sdk, "Core", "live2dcubismcore.min.js");
const modelDir = path.join(L2D, "haru", "runtime");
if (!core || !fs.existsSync(core) || !fs.existsSync(path.join(modelDir, "haru.model3.json"))) { console.error(`missing Cubism Core or Haru under ${L2D}`); process.exit(2); }
const pub = path.join(ROOT, ".cache", "public-chess-host-live2d");
const ignored = (p) => { try { execFileSync("git", ["check-ignore", "-q", p], { cwd: ROOT }); return true; } catch { return false; } };
if (!ignored(path.join(pub, "chess-host-live2d", "live2dcubismcore.min.js")) || !ignored(path.join(OUT, "x.mp4"))) { console.error("refusing: staging folder or output folder is not git-ignored"); process.exit(2); }

// 1. narration (Kokoro, ElevenLabs off)
const sbPath = path.join(ROOT, "chess-host-live2d", "storyboard.json");
const sb = JSON.parse(fs.readFileSync(sbPath, "utf8"));
// ElevenLabs when a key is on this Mac (narrate.py reads ~/.config/purplelink/elevenlabs-api-key and never prints it); --kokoro forces local Kokoro.
const narrEnv = flag("kokoro") ? { ...process.env, ELEVENLABS_DISABLE: "1" } : process.env;
if (!flag("skip-narrate")) execFileSync(PY, [path.join(ROOT, "narrate.py"), sbPath], { stdio: "inherit", env: narrEnv });
const analysisPath = path.join(ROOT, ".cache", "chess-host-live2d", "analysis.json");
if (!fs.existsSync(analysisPath)) execFileSync("node", [path.join(ROOT, "chess-host-live2d", "analyze.mjs"), "0hLsm", "18"], { stdio: "inherit" });
const analysis = JSON.parse(fs.readFileSync(analysisPath, "utf8"));
const { Chess } = await import(pathToFileURL(path.join(ROOT, "..", "site/assets/vendor/chessjs/chess-1.4.0.js")).href);
const timing = JSON.parse(fs.readFileSync(path.join(ROOT, ".cache", sb.id, "timing.json"), "utf8"));
say(`narration engines: ${[...new Set(timing.scenes.map((s) => s.engine))].join(", ")}`);

// 2. one PCM track with lead-in, gaps and tail (same timing as the VRM spike so the clips compare)
const decode = (file, sr) => {
  const raw = execFileSync("ffmpeg", ["-loglevel", "error", "-i", file, "-ac", "1", "-ar", String(sr), "-f", "s16le", "-"], { maxBuffer: 1 << 28 });
  return new Int16Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength));
};
const join = (parts) => { const all = new Int16Array(parts.reduce((n, c) => n + c.length, 0)); let o = 0; for (const c of parts) { all.set(c, o); o += c.length; } return all; };
const sil = (s, sr) => new Int16Array(Math.round(s * sr));
const chunks = [sil(LEAD, SR)], hi = [sil(LEAD, OUT_SR)], words = [], cues = [], boardEv = [];
let at = LEAD;
for (const sc of timing.scenes) {
  const mp3 = path.join(ROOT, ".cache", sb.id, "audio", `scene-${sc.index}.mp3`);
  const pcm = decode(mp3, SR);
  for (const w of sc.words) words.push({ word: w.word, start: w.start + at, end: w.end + at });
  for (const c of sb.scenes[sc.index].cues || []) cues.push({ t: c.at + at, expr: c.expr, dur: c.dur });
  for (const e of sb.scenes[sc.index].board || []) boardEv.push({ ...e, t: e.at + at });
  chunks.push(pcm, sil(GAP, SR));
  const full = new Int16Array(Math.round((pcm.length / SR) * OUT_SR));
  full.set(decode(mp3, OUT_SR).subarray(0, full.length));
  hi.push(full, sil(GAP, OUT_SR));
  at += pcm.length / SR + GAP;
}
chunks.push(sil(TAIL, SR)); hi.push(sil(TAIL, OUT_SR));
const pcm = join(chunks), track44 = join(hi), seconds = pcm.length / SR;

// 3. mouth tracks. Vowel mode: ParamMouthOpenY from the vowel weights, ParamMouthForm from a light vowel guess
// (ee/ih spread the lips, ou/oh round them). Loud mode: openness from loudness only, form fixed at 0.
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
let t = Date.now();
const { frames: rows, open } = lipsync(pcm, SR, FPS, words, "words", 0);
const mouthVowel = rows.map(([aa, ih, ou, ee, oh]) => [
  Math.round(clamp(aa + 0.8 * oh + 0.55 * ou + 0.45 * ee + 0.4 * ih, 0, 1) * 1000) / 1000,
  Math.round(clamp(ee + 0.6 * ih - ou - 0.5 * oh, -1, 1) * 1000) / 1000,
]);
let cur = 0;
const mouthLoud = open.map((o) => { cur += (o - cur) * (o > cur ? 0.65 : 0.4); return [Math.round(cur * 1000) / 1000, 0]; });
const frames = rows.length;
say(`lip-sync: ${frames} frames from ${seconds.toFixed(1)}s of audio in ${secs(t).toFixed(2)}s`);
// board events -> position, last move, marks and arrows, resolved here so the renderer only reads data
const board = boardEv.sort((a, b) => a.t - b.t).map((e) => {
  const base = analysis.plies[e.ply], g = new Chess(base.fen);
  let last = base.move ? [base.move.from, base.move.to] : [], sans = [];
  for (const u of e.play || []) { const mv = g.move({ from: u.slice(0, 2), to: u.slice(2, 4) }); last = [mv.from, mv.to]; sans.push(mv); }
  const varSan = sans.length ? sans.map((m) => `${m.color === "w" ? "28." : "27..."}${m.san}`).join(" ") : null;
  return { t: Math.round(e.t * 1000) / 1000, ply: e.ply, evalPly: e.ply, fen: g.fen(), last, note: e.note || "", marks: e.marks || [], arrows: e.arrows || [], varSan };
});
const track = { board, analysis, lip: rows, open, cues, words, blinks: blinkSchedule(seconds), mouthVowel, mouthLoud, frames };

// 4. stage public files (ignored cache) and bundle the spike's own entry
fs.rmSync(pub, { recursive: true, force: true });
const stage = path.join(pub, "chess-host-live2d");
fs.mkdirSync(path.join(stage, "haru"), { recursive: true });
fs.copyFileSync(core, path.join(stage, "live2dcubismcore.min.js"));
fs.cpSync(modelDir, path.join(stage, "haru"), { recursive: true });
fs.cpSync(path.join(ROOT, "..", "site/games/chess/pieces/purplelink"), path.join(stage, "pieces"), { recursive: true }); // our own piece set (repo files)
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "s16le", "-ar", String(OUT_SR), "-ac", "1", "-i", "-", path.join(stage, "narration.wav")], { input: Buffer.from(track44.buffer) });
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, "track.json"), JSON.stringify(track));
t = Date.now();
const serveUrl = await bundle({ entryPoint: path.join(ROOT, "src", "chesshost-live2d", "index.jsx"), publicDir: pub });
say(`bundle: ${secs(t).toFixed(1)}s`);

// 5. render
const lipMode = opt("lip", "vowel"), suffix = opt("suffix", "");
const inputProps = { track, lipMode };
const conc = Number(opt("concurrency", 4));
let metaSeen = false;
const onBrowserLog = (l) => {
  if (l.text.startsWith("CHESSHOST_META") && !metaSeen) { metaSeen = true; say(l.text); }
  else if (l.type === "error" || l.text.startsWith("CHESSHOST")) console.error(l.text);
};
for (const id of opt("only", "L2dDashWide,L2dDashTall,L2dBoardWide,L2dBoardTall,L2dAloneWide,L2dAloneTall").split(",")) {
  const comp = await selectComposition({ serveUrl, id, inputProps, chromiumOptions: GL });
  const stills = opt("stills", "");
  if (stills) {
    for (const s of stills.split(",")) {
      await renderStill({ composition: comp, serveUrl, output: path.join(OUT, "stills", `${id}${suffix}-${Number(s).toFixed(2).padStart(5, "0")}.png`), inputProps, frame: Math.round(Number(s) * FPS), chromiumOptions: GL, timeoutInMilliseconds: 120000, onBrowserLog, logLevel: "error" });
    }
    say(`${id}: stills ${stills}`);
    continue;
  }
  t = Date.now();
  await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 17, outputLocation: path.join(OUT, `${id}${suffix}.mp4`), audioCodec: "aac", inputProps, concurrency: conc, chromiumOptions: GL, timeoutInMilliseconds: 120000, onBrowserLog, logLevel: "error" });
  const s = secs(t), clip = comp.durationInFrames / FPS;
  say(`${id}${suffix}: ${comp.durationInFrames} frames in ${s.toFixed(1)}s = ${(comp.durationInFrames / s).toFixed(1)} fps, ${(clip / s).toFixed(2)}x real time, ${(s / clip * 60).toFixed(0)}s of render per minute of video (concurrency ${conc}, lip ${lipMode})`);
}
fs.appendFileSync(path.join(OUT, "run-log.txt"), `--- ${new Date().toISOString()} ${args.join(" ")}\n${log.join("\n")}\n`);
