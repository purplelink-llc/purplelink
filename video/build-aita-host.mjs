// node build-aita-host.mjs --story <story.json> [--bg <1080x1920 background mp4>] [--out <dir>] [--skip-narrate] [--stills 3,20] [--clip a-b]
// An AITA Short hosted by Ines (the chess channel's jenny Live2D model) with ElevenLabs Charlotte (Eleven v4) narrating, used by the daily
// AITA job in TikTokPipeline (AITA_HOST=ines). The mouth model and loudness steps match the chess host spike (draft PR 976). Nothing here
// uploads or posts. Cubism Core and the model are never committed: they are read from outside the repo and staged into video/.cache
// (git-ignored). Defaults: Core at ~/.purplelink/chess-host/live2d/sdk/CubismSdkForWeb-*/Core/live2dcubismcore.min.js (Live2D's SDK
// download, licence click needed), model at ~/.purplelink/chess-host/avatar/jenny-3713392-raw/export/j2201 (bought on Booth, 3713392).
// story.json: { "id": "aita-...", "title": "...", "body": "paragraphs separated by blank lines",
//               optional for a multi-part story: "lead" (spoken first instead of the title, e.g. "Part 2."), "outro" (spoken last
//               instead of the "Am I the jerk?" line, e.g. "Follow for part 3"), "endCard" (end card text instead of "Am I the jerk?") }
// --words-out <file> writes the word timings of the finished video (for a caption track); --name <stem> names the mp4.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { lipsync } from "./chess-host-live2d/lipsync.mjs";
import { blinkSchedule } from "./src/chesshost-live2d/motion.js";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const flag = (n) => args.includes(`--${n}`);
const PY = fs.existsSync("/Library/Frameworks/Python.framework/Versions/3.12/bin/python3") ? "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" : "python3";
const HOME = os.homedir();
const L2D = path.resolve(opt("l2d", path.join(HOME, ".purplelink/chess-host/live2d")));
const MODEL_DIR = path.resolve(opt("model-dir", path.join(HOME, ".purplelink/chess-host/avatar/jenny-3713392-raw/export/j2201")));
const MODEL_FILE = opt("model-file", "j2201.model3.json"), MODEL = opt("model", "jenny");
const OUT = path.resolve(opt("out", path.join(ROOT, "out", "aita-host")));
const FPS = 30, SR = 16000, OUT_SR = 44100, LEAD = 0.5, TAIL = 2.6, GAP = 0.35, GL = { gl: "angle" };
const LUFS = opt("lufs", "-14");
const log = []; const say = (m) => { console.log(m); log.push(m); };

const storyPath = opt("story", null);
if (!storyPath) { console.error("--story <story.json> is required"); process.exit(2); }
const story = JSON.parse(fs.readFileSync(path.resolve(storyPath), "utf8"));
const sdk = fs.existsSync(path.join(L2D, "sdk")) ? fs.readdirSync(path.join(L2D, "sdk")).find((d) => d.startsWith("CubismSdkForWeb")) : null;
const core = sdk && path.join(L2D, "sdk", sdk, "Core", "live2dcubismcore.min.js");
if (!core || !fs.existsSync(core) || !fs.existsSync(path.join(MODEL_DIR, MODEL_FILE))) { console.error("missing Cubism Core or the model"); process.exit(2); }
const pub = path.join(ROOT, ".cache", "public-aita-host"); // own staging folder: the chess build clears public-chess-host-live2d
const ignored = (p) => { try { execFileSync("git", ["check-ignore", "-q", p], { cwd: ROOT }); return true; } catch { return false; } };
if (!ignored(path.join(pub, "chess-host-live2d", "x.js")) || (!path.relative(path.join(ROOT, ".."), OUT).startsWith("..") && !ignored(path.join(OUT, "x.mp4")))) { console.error("refusing: staging folder or output folder is not git-ignored"); process.exit(2); }

// 1. storyboard: title, then one scene per paragraph, then the standing outro. Charlotte only; narrate.py stops rather than switch voice.
// Always "Am I the jerk?" in the host Shorts (Ben 2026-12-06): the spoken title, the outro and the end card never say AITA or a-hole.
const jerk = (t) => t.replace(/\bAITA\b/gi, "am I the jerk").replace(/\ban (a-?hole|asshole)\b/gi, "a jerk").replace(/\b(a-?hole|asshole)(s?)\b/gi, "jerk$2");
const clean = (s) => {
  const t = s.replace(/\s+/g, " ").trim(), m = /^(AITA|WIBTA)\s*[-:,]?\s*(for\s+)?/i.exec(t);
  if (!m) return jerk(t);
  const rest = t.slice(m[0].length);
  return m[2] ? `Am I the jerk for ${rest}` : `Am I the jerk? ${rest.charAt(0).toUpperCase()}${rest.slice(1)}`;
};
const paras = story.body.split(/\n\s*\n/).map((p) => jerk(p.replace(/\s+/g, " ").trim())).filter(Boolean);
const last = paras[paras.length - 1];
if (/^so,?\s+(aita|am i the jerk)\b/i.test(last)) paras.pop(); // the closing question is replaced by the outro
const outro = story.outro ? jerk(story.outro) : "So, am I the jerk? Tell me in the comments.";
const lead = story.lead ? jerk(story.lead) : clean(story.title);
const scenes = [lead, ...paras, outro].map((narration) => ({ narration }));
const chars = scenes.reduce((n, s) => n + s.narration.length, 0);
const cap = Number(opt("max-chars", 1100));
if (chars > cap) { console.error(`story is ${chars} characters, over the ${cap} cap (--max-chars)`); process.exit(2); }
const id = story.id || "aita-sample";
const sbPath = path.join(ROOT, ".cache", `${id}-storyboard.json`);
fs.mkdirSync(path.dirname(sbPath), { recursive: true });
// Charlotte on Eleven v4 (Ben 2026-12-06); --eleven-model overrides
fs.writeFileSync(sbPath, JSON.stringify({ id, voice: "ines-charlotte", eleven_model: opt("eleven-model", "eleven_v4"), rate: "0%", eleven_only: true, scenes }));
say(`story ${id}: ${scenes.length} scenes, ${chars} characters to narrate`);
if (!flag("skip-narrate")) execFileSync(PY, [path.join(ROOT, "narrate.py"), sbPath], { stdio: "inherit" });
const timing = JSON.parse(fs.readFileSync(path.join(ROOT, ".cache", id, "timing.json"), "utf8"));
say(`narration engines: ${[...new Set(timing.scenes.map((s) => s.engine))].join(", ")}`);

// 2. one PCM track: lead-in, scenes with gaps, tail for the end card
const decode = (file, sr) => { const raw = execFileSync("ffmpeg", ["-loglevel", "error", "-i", file, "-ac", "1", "-ar", String(sr), "-f", "s16le", "-"], { maxBuffer: 1 << 28 }); return new Int16Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength)); };
const join = (parts) => { const all = new Int16Array(parts.reduce((n, c) => n + c.length, 0)); let o = 0; for (const c of parts) { all.set(c, o); o += c.length; } return all; };
const sil = (s, sr) => new Int16Array(Math.round(s * sr));
const chunks = [sil(LEAD, SR)], hi = [sil(LEAD, OUT_SR)], words = [], perScene = [];
let at = LEAD;
for (const sc of timing.scenes) {
  const mp3 = path.join(ROOT, ".cache", id, "audio", `scene-${sc.index}.mp3`), pcm = decode(mp3, SR);
  const toks = scenes[sc.index].narration.split(/\s+/).filter(Boolean), same = toks.length === sc.words.length;
  sc.words.forEach((w, k) => words.push({ word: same ? toks[k] : w.word, start: w.start + at, end: w.end + at }));
  perScene[sc.index] = sc.words.length;
  chunks.push(pcm, sil(GAP, SR));
  const full = new Int16Array(Math.round((pcm.length / SR) * OUT_SR)); full.set(decode(mp3, OUT_SR).subarray(0, full.length));
  hi.push(full, sil(GAP, OUT_SR));
  at += pcm.length / SR + GAP;
}
chunks.push(sil(TAIL, SR)); hi.push(sil(TAIL, OUT_SR));
const pcm = join(chunks), track44 = join(hi), seconds = pcm.length / SR;

// 3. mouth: same hybrid model and jenny mapping as the chess Shorts (loudness times openness, vowel changes jaw and lip form, b/m/p close the lips)
const clamp = (x, a, b) => Math.min(b, Math.max(a, x)), r3 = (x) => Math.round(x * 1000) / 1000;
const { frames: rows, open, vow, scale } = lipsync(pcm, SR, FPS, words, "words", 0);
const OPEN_BY_VOWEL = [1, 0.4, 0.55, 0.45, 0.8], FORM_BY_VOWEL = [0.1, 0.55, -0.9, 1, -0.5];
const MF = opt("mouth-form", "0.15,0.75").split(",").map(Number), formMap = (f) => MF[0] + ((f + 1) / 2) * (MF[1] - MF[0]);
const env = []; { let c = 0; for (const o of open) { c += (o - c) * (o > c ? 0.7 : 0.5); env.push(c); } }
const mouthVowel = []; { let vo = 0.7, fm = 0;
  for (let f = 0; f < env.length; f++) {
    const g = Math.min(env.length - 1, f + 1);
    vo += (OPEN_BY_VOWEL[vow[g]] - vo) * 0.5; fm += (FORM_BY_VOWEL[vow[g]] * Math.min(1, env[g] * 2) - fm) * 0.5;
    const closure = scale[g] < 0.1 ? 0.1 : 0.55 + 0.45 * scale[g];
    mouthVowel.push([r3(clamp(env[g] * (0.6 + 0.4 * vo) * closure, 0, 1)), r3(formMap(clamp(fm, -1, 1)))]);
  } }
const frames = rows.length;
say(`lip-sync: ${frames} frames from ${seconds.toFixed(1)}s of audio`);

// 4. loudness to -14 LUFS (two-pass loudnorm, then gain and limiter until within 0.2 LU), as in the chess build
fs.rmSync(pub, { recursive: true, force: true });
const stage = path.join(pub, "chess-host-live2d");
fs.mkdirSync(path.join(stage, MODEL), { recursive: true });
fs.copyFileSync(core, path.join(stage, "live2dcubismcore.min.js"));
fs.cpSync(MODEL_DIR, path.join(stage, MODEL), { recursive: true });
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "s16le", "-ar", String(OUT_SR), "-ac", "1", "-i", "-", path.join(stage, "narration-raw.wav")], { input: Buffer.from(track44.buffer) });
{ const raw = path.join(stage, "narration-raw.wav"), tgt = `I=${LUFS}:TP=-2.5:LRA=7`;
  const meas = spawnSync("ffmpeg", ["-hide_banner", "-nostats", "-i", raw, "-af", `loudnorm=${tgt}:print_format=json`, "-f", "null", "-"], { encoding: "utf8" }).stderr;
  const m = JSON.parse(meas.match(/\{[^{}]*\}/)[0]);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", raw, "-af", `loudnorm=${tgt}:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true`, "-ar", String(OUT_SR), path.join(stage, "narration.wav")]);
  const lufsOf = (f) => Number(/I:\s+(-?[\d.]+) LUFS/.exec(spawnSync("ffmpeg", ["-hide_banner", "-nostats", "-i", f, "-af", "ebur128=peak=true", "-f", "null", "-"], { encoding: "utf8" }).stderr.split("Summary:")[1] || "")?.[1]);
  const nw = path.join(stage, "narration.wav"), tmpw = path.join(stage, "narration-g.wav");
  for (let pass = 0; pass < 3; pass++) {
    const got = lufsOf(nw), gain = Number(LUFS) - got;
    if (!Number.isFinite(gain) || Math.abs(gain) > 4 || (pass > 0 && Math.abs(gain) <= 0.2)) break;
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", nw, "-af", `volume=${gain.toFixed(2)}dB,alimiter=limit=0.77:attack=3:release=60:level=false`, tmpw]);
    fs.renameSync(tmpw, nw); say(`loudness pass ${pass + 1}: ${got} LUFS, gain ${gain.toFixed(2)} dB, then limiter`);
  }
  fs.rmSync(raw); }

// 5. background: one of the generated AITA clips (our own footage), staged next to the narration
const bg = opt("bg", null);
if (bg) fs.copyFileSync(path.resolve(bg), path.join(stage, "bg.mp4"));
const pin = opt("pin", "ParamBodyAngleX=0,ParamBodyAngleY=0,ParamBodyAngleZ=0,YureJusin=0").split(",");
const prof = opt("model-profile", "0.364,0.145").split(",").map(Number);
const track = { hostModel: `${MODEL}/${MODEL_FILE}`, hostProfile: { top: prof[0], size: prof[1] }, hostHide: [], hostSuper: Number(opt("model-super", 2)), hostPin: pin,
  meta: { bodyStart: perScene[0] || 0, bodyEnd: words.length - (perScene[scenes.length - 1] || 0), // card slice from the timed words themselves
    title: clean(story.title), endCard: story.endCard || null, bg: bg ? "bg.mp4" : null, bgFrames: bg ? Math.floor(Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path.resolve(bg)]).toString()) * FPS) : 0, disclosure: "AI host and voice" }, sceneStarts: [], board: [], chapters: [], cues: [{ t: 0.15, expr: "smile", dur: 1.8 }],
  lip: rows, open, words, blinks: blinkSchedule(seconds), mouthVowel, mouthLoud: mouthVowel, frames };
fs.mkdirSync(OUT, { recursive: true });
let t = Date.now();
const serveUrl = await bundle({ entryPoint: path.join(ROOT, "src", "chesshost-live2d", "aita-index.jsx"), publicDir: pub });
say(`bundle: ${((Date.now() - t) / 1000).toFixed(1)}s`);
const inputProps = { track, lipMode: "vowel" };
const comp = await selectComposition({ serveUrl, id: "L2dAita", inputProps, chromiumOptions: GL });
const onBrowserLog = (l) => { if (l.type === "error") console.error(l.text); };
const stills = opt("stills", "");
if (stills) {
  for (const s of stills.split(",")) await renderStill({ composition: comp, serveUrl, output: path.join(OUT, "stills", `${id}-${Number(s).toFixed(2).padStart(5, "0")}.png`), inputProps, frame: Math.round(Number(s) * FPS), chromiumOptions: GL, timeoutInMilliseconds: 120000, onBrowserLog, logLevel: "error" });
  say(`stills ${stills}`);
} else {
  const file = path.join(OUT, `${opt("name", id)}.mp4`); t = Date.now();
  await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 17, outputLocation: file, audioCodec: "aac", inputProps, concurrency: Number(opt("concurrency", 4)), chromiumOptions: GL, timeoutInMilliseconds: 180000, onBrowserLog, logLevel: "error", ...(opt("clip", null) ? { frameRange: opt("clip").split("-").map(Number) } : {}) });
  const probe = (a) => execFileSync("ffprobe", ["-v", "error", ...a, file]).toString().trim();
  const [w, h] = probe(["-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0"]).split(",").map(Number);
  say(`qa: ${w}x${h}, audio ${probe(["-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0"]) || "none"}, ${(fs.statSync(file).size / 1e6).toFixed(1)} MB, ${(comp.durationInFrames / FPS).toFixed(1)} s, rendered in ${((Date.now() - t) / 1000).toFixed(0)} s`);
}
if (opt("words-out", null)) fs.writeFileSync(path.resolve(opt("words-out")), JSON.stringify({ duration: frames / FPS, words: words.map((w) => ({ word: w.word, start: Math.round(w.start * 1000) / 1000, end: Math.round(w.end * 1000) / 1000 })) }));
fs.appendFileSync(path.join(OUT, "run-log.txt"), `--- ${new Date().toISOString()} ${args.join(" ")}\n${log.join("\n")}\n`);
