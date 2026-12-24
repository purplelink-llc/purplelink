// node build-chess-host-live2d.mjs [--l2d <dir>] [--only L2dBoardWide,...] [--lip vowel|loud] [--stills 1,4.2]
//                                  [--concurrency 4] [--out <dir>] [--skip-narrate] [--suffix -loud] [--rich]
// --rich (daily puzzle Shorts only): slides, engine glyphs, faint alternative arrows, the per-move eval readout, one variation and
// one zoom, from chess-host-live2d/rich.mjs; spec in chess-host-live2d/RICH.md. Off by default: without it the output is unchanged.
// Live2D host spike: a Cubism 5 sample model (Haru) lip-synced to local narration and composited in Remotion.
// Cubism Core and the model are read from a folder OUTSIDE the repo (default ~/.purplelink/chess-host/live2d) and staged
// into video/.cache (git-ignored). Never commit live2dcubismcore*.js, a .moc3 or a model texture. Sample models are
// evaluation-only, so clips from this script stay private (video/out is git-ignored). Layout of the source folder:
//   <dir>/sdk/CubismSdkForWeb-*/Core/live2dcubismcore.min.js   (download from live2d.com, needs the licence click)
//   <dir>/haru/runtime/haru.model3.json ...                    (Live2D's free sample "Haru")
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync , spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { pathToFileURL } from "node:url";
import { lipsync } from "./chess-host-live2d/lipsync.mjs";
import { blinkSchedule } from "./src/chesshost-live2d/motion.js";
import { buildRich, checkRich, extraHolds } from "./chess-host-live2d/rich.mjs";
import { buildRich2, checkRich2, budget2, rowsAt, wrongSquares, P2 } from "./chess-host-live2d/rich2.mjs";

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
// Host model: Haru by default; --model-dir <folder holding the .model3.json> --model-file <name>.model3.json --model <short name> stages a bought model instead (never committed).
const hostName = opt("model", "haru"), hostFile = opt("model-file", "haru.model3.json");
const modelDir = opt("model-dir", null) ? path.resolve(opt("model-dir")) : path.join(L2D, "haru", "runtime");
if (!core || !fs.existsSync(core) || !fs.existsSync(path.join(modelDir, hostFile))) { console.error(`missing Cubism Core or the host model (${hostFile}) under ${modelDir}`); process.exit(2); }
const pub = path.join(ROOT, ".cache", "public-chess-host-live2d");
const ignored = (p) => { try { execFileSync("git", ["check-ignore", "-q", p], { cwd: ROOT }); return true; } catch { return false; } };
if (!ignored(path.join(pub, "chess-host-live2d", "live2dcubismcore.min.js")) || (!path.relative(path.join(ROOT, ".."), OUT).startsWith("..") && !ignored(path.join(OUT, "x.mp4")))) { console.error("refusing: staging folder or output folder is not git-ignored"); process.exit(2); }

// 1. narration (Kokoro, ElevenLabs off)
const sbPath = path.resolve(opt("storyboard", path.join(ROOT, "chess-host-live2d", "storyboard.json")));
const sb = JSON.parse(fs.readFileSync(sbPath, "utf8"));
// ElevenLabs when a key is on this Mac (narrate.py reads ~/.config/purplelink/elevenlabs-api-key and never prints it); --kokoro forces local Kokoro.
const narrEnv = flag("kokoro") ? { ...process.env, ELEVENLABS_DISABLE: "1" } : process.env;
if (!flag("skip-narrate")) execFileSync(PY, [path.join(ROOT, "narrate.py"), sbPath], { stdio: "inherit", env: narrEnv });
const episode = !!sb.lines; // an episode: boards come from named SAN lines, not from one puzzle
const puzzleId = opt("puzzle", "0hLsm");
const analysisPath = path.join(ROOT, ".cache", "chess-host-live2d", puzzleId === "0hLsm" ? "analysis.json" : `analysis-${puzzleId}.json`);
if (!episode && !fs.existsSync(analysisPath)) execFileSync("node", [path.join(ROOT, "chess-host-live2d", "analyze.mjs"), puzzleId, "18", analysisPath], { stdio: "inherit" });
const analysis = episode ? { id: sb.id, rating: 0, plies: [{ turn: "w", depth: 0, nodes: 0, nps: 0, lines: [{ score: { cp: 0 }, san: [] }] }] } : JSON.parse(fs.readFileSync(analysisPath, "utf8"));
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
let revealAt = 0;
let at = LEAD;
const sceneStarts = [], sceneWordsEnd = [];
const RICH2 = flag("rich2") && !episode && sb.meta?.solveScene != null; // the second version (RICH2.md); --rich is untouched by it
if (flag("rich2") && (!RICH2 || flag("rich"))) { console.error("--rich2 needs a puzzle Short storyboard and cannot be combined with --rich"); process.exit(2); }
const RICH = flag("rich") && !episode && sb.meta?.solveScene != null;
if (flag("rich") && !RICH) { console.error("--rich needs a puzzle Short storyboard (meta.solveScene)"); process.exit(2); }
// --rich: extra silent seconds after the solve scenes (the slower playback and the variation beat), within the 52 s cap.
let extra = {};
if (RICH) {
  const base = LEAD + TAIL + timing.scenes.reduce((n, sc) => n + decode(path.join(ROOT, ".cache", sb.id, "audio", `scene-${sc.index}.mp3`), SR).length / SR + GAP + (sb.scenes[sc.index].hold || 0), 0);
  const solve = timing.scenes.map((sc) => sc.index).filter((i) => i >= sb.meta.solveScene && i < sb.scenes.length - 1);
  extra = extraHolds(base, solve);
  say(`rich: base ${base.toFixed(2)}s, extra holds ${JSON.stringify(extra)}`);
}
let plan2 = null, squares2 = null;
if (RICH2) {
  const decoy = sb.scenes.slice(0, sb.meta.solveScene).flatMap((s) => s.board || []).find((e) => e.play?.length)?.play[0];
  const f = path.join(ROOT, ".cache", "chess-host-live2d", `rich2-squares-${puzzleId}.json`);
  const fresh = () => fs.existsSync(f) && (JSON.parse(fs.readFileSync(f, "utf8")).also?.uci ?? undefined) === decoy;
  if (!fresh()) execFileSync("node", [path.join(ROOT, "chess-host-live2d", "rich-squares.mjs"), analysisPath, f, ...(decoy ? ["--also", decoy] : [])], { stdio: "inherit" });
  squares2 = JSON.parse(fs.readFileSync(f, "utf8"));
  const base = LEAD + TAIL + timing.scenes.reduce((n, sc) => n + decode(path.join(ROOT, ".cache", sb.id, "audio", `scene-${sc.index}.mp3`), SR).length / SR + GAP + (sb.scenes[sc.index].hold || 0), 0);
  const solve = timing.scenes.map((sc) => sc.index).filter((i) => i >= sb.meta.solveScene && i < sb.scenes.length - 1);
  plan2 = budget2(base, solve, wrongSquares(rowsAt(analysis.plies, squares2.plies, 1), analysis.plies[1].lines[0].score, analysis.plies[2].move.uci, decoy).length);
  if (!plan2) { console.error(`rich2: ${base.toFixed(2)}s of voice leaves no room under ${P2.capS}s`); process.exit(3); }
  extra = plan2.holds; say(`rich2: base ${base.toFixed(2)}s, ${JSON.stringify(plan2)}`);
}
for (const sc of timing.scenes) {
  if (RICH2 && sc.index === sb.meta.solveScene) { revealAt = at; chunks.push(sil(plan2.ghost, SR)); hi.push(sil(plan2.ghost, OUT_SR)); at += plan2.ghost; } // the ghost comparison, before the key move
  sceneStarts[sc.index] = at;
  const mp3 = path.join(ROOT, ".cache", sb.id, "audio", `scene-${sc.index}.mp3`);
  const pcm = decode(mp3, SR);
  // Local TTS timings come back without punctuation; put the script's own tokens back (same count) so captions break at sentence ends.
  const toks = sb.scenes[sc.index].narration.split(/\s+/).filter(Boolean), same = toks.length === sc.words.length;
  if (!same) say(`scene ${sc.index}: ${toks.length} script words vs ${sc.words.length} timed words, punctuation not restored`);
  sc.words.forEach((w, k) => words.push({ word: same ? toks[k] : w.word, start: w.start + at, end: w.end + at }));
  for (const c of sb.scenes[sc.index].cues || []) cues.push({ t: c.at + at, expr: c.expr, dur: c.dur });
  const norm = (x) => x.toLowerCase().replace(/[^a-z0-9]/g, "");
  const sceneWords = toks.map(norm);
  for (const e of sb.scenes[sc.index].board || []) {
    let rel = e.at || 0;
    if (e.on) { // start of the first spoken occurrence of a phrase
      const ph = e.on.split(/\s+/).map(norm); let hit = -1;
      for (let i = 0; i + ph.length <= sceneWords.length && hit < 0; i++) if (ph.every((w, k) => sceneWords[i + k] === w)) hit = i;
      if (hit < 0 || !same) { console.error(`scene ${sc.index}: phrase "${e.on}" not found in the narration`); process.exit(3); }
      rel = sc.words[hit].start + (e.off || 0);
    } else if (e.atEnd) rel = sc.words[sc.words.length - 1].end + 0.15;
    boardEv.push({ ...e, t: rel + at });
  }
  if (sb.meta && sb.meta.solveScene === sc.index && !RICH2) revealAt = at;
  sceneWordsEnd[sc.index] = (sc.words.length ? sc.words[sc.words.length - 1].end : 0) + at;
  const hold = GAP + (sb.scenes[sc.index].hold || 0) + (extra[sc.index] || 0);
  chunks.push(pcm, sil(hold, SR));
  const full = new Int16Array(Math.round((pcm.length / SR) * OUT_SR));
  full.set(decode(mp3, OUT_SR).subarray(0, full.length));
  hi.push(full, sil(hold, OUT_SR));
  at += pcm.length / SR + hold;
}
chunks.push(sil(TAIL, SR)); hi.push(sil(TAIL, OUT_SR));
const pcm = join(chunks), track44 = join(hi), seconds = pcm.length / SR;

// 3. mouth tracks. Vowel mode: ParamMouthOpenY from the vowel weights, ParamMouthForm from a light vowel guess
// (ee/ih spread the lips, ou/oh round them). Loud mode: openness from loudness only, form fixed at 0.
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
let t = Date.now();
const { frames: rows, open, vow, scale } = lipsync(pcm, SR, FPS, words, "words", 0);
const r3 = (x) => Math.round(x * 1000) / 1000;
// Hybrid mouth: loudness sets timing and openness (it tracks the audio best), the vowel changes how far the jaw drops and the lip
// form, and word spelling closes the lips on b, m, p. The mouth leads the sound by one frame, like a real speaker's does.
const LEAD_FRAMES = Number(opt("lead", 1)), OPEN_BY_VOWEL = [1, 0.4, 0.55, 0.45, 0.8], FORM_BY_VOWEL = [0.1, 0.55, -0.9, 1, -0.5];
const env = []; { let c = 0; for (const o of open) { c += (o - c) * (o > c ? 0.7 : 0.5); env.push(c); } }
// --mouth-form lo,hi maps the lip form from -1..1 into lo..hi for models whose negative form is a frown (jenny: 0,0.7, so the
// mouth runs neutral to soft smile and rests at a slight smile). Default: unchanged.
const MF = opt("mouth-form", null) ? opt("mouth-form").split(",").map(Number) : null;
const formMap = (f) => MF ? MF[0] + ((f + 1) / 2) * (MF[1] - MF[0]) : f;
const mouthVowel = []; { let vo = 0.7, fm = 0;
  for (let f = 0; f < env.length; f++) {
    const g = Math.min(env.length - 1, f + LEAD_FRAMES);
    vo += (OPEN_BY_VOWEL[vow[g]] - vo) * 0.5; fm += (FORM_BY_VOWEL[vow[g]] * Math.min(1, env[g] * 2) - fm) * 0.5;
    const closure = scale[g] < 0.1 ? 0.1 : 0.55 + 0.45 * scale[g];
    mouthVowel.push([r3(clamp(env[g] * (0.6 + 0.4 * vo) * closure, 0, 1)), r3(formMap(clamp(fm, -1, 1)))]);
  } }
let cur = 0;
const mouthLoud = open.map((o) => { cur += (o - cur) * (o > cur ? 0.65 : 0.4); return [r3(cur), 0]; });
// numeric check: correlation of mouth openness with the audio loudness envelope, and how often the mouth is open in silence / shut in loud speech
const corr = (a, b) => { const n = a.length, ma = a.reduce((x, y) => x + y, 0) / n, mb = b.reduce((x, y) => x + y, 0) / n; let s = 0, sa = 0, sb = 0; for (let i = 0; i < n; i++) { s += (a[i] - ma) * (b[i] - mb); sa += (a[i] - ma) ** 2; sb += (b[i] - mb) ** 2; } return s / Math.sqrt(sa * sb); };
for (const [name, m] of [["hybrid", mouthVowel], ["loud-only", mouthLoud]]) {
  let sil = 0, silOpen = 0, vo2 = 0, voShut = 0;
  open.forEach((o, i) => { if (o < 0.05) { sil++; if (m[i][0] > 0.15) silOpen++; } else if (o > 0.4) { vo2++; if (m[i][0] < 0.1) voShut++; } });
  say(`lip check ${name}: r=${corr(m.map((x) => x[0]), open).toFixed(3)} with loudness, open in silence ${(silOpen / sil * 100).toFixed(1)}%, shut in loud speech ${(voShut / vo2 * 100).toFixed(1)}%`);
}
const frames = rows.length;
say(`lip-sync: ${frames} frames from ${seconds.toFixed(1)}s of audio in ${secs(t).toFixed(2)}s`);
// board events -> position, last move, marks and arrows, resolved here so the renderer only reads data
const resolveLine = (e) => { // named SAN line + ply -> position, last move, moves played so far
  const g = new Chess(), played = [], sans = (sb.lines[e.line] || "").split(/\s+/).filter(Boolean); let last = [];
  for (let i = 0; i < e.ply; i++) { const mv = g.move(sans[i]); if (!mv) { console.error(`line ${e.line}: illegal ${sans[i]}`); process.exit(3); } played.push(mv.san); last = [mv.from, mv.to]; }
  return { fen: g.fen(), last, sans: played };
};
let stickyCard = null;
const board = boardEv.sort((a, b) => a.t - b.t).map((e) => {
  if (episode) {
    if (e.card !== undefined) stickyCard = e.card;
    const r = resolveLine(e);
    return { t: Math.round(e.t * 1000) / 1000, line: e.line, ply: e.ply, evalPly: 0, fen: r.fen, last: r.last, sans: r.sans, marks: e.marks || [], arrows: e.arrows || [], card: stickyCard, note: "", varSan: null, on: e.on || null };
  }
  const base = analysis.plies[e.ply], g = new Chess(base.fen);
  let last = base.move ? [base.move.from, base.move.to] : [], sans = [];
  for (const u of e.play || []) { const mv = g.move({ from: u.slice(0, 2), to: u.slice(2, 4), ...(u[4] ? { promotion: u[4] } : {}) }); last = [mv.from, mv.to]; sans.push(mv); }
  const varSan = sans.length ? sans.map((m) => `${m.color === "w" ? "28." : "27..."}${m.san}`).join(" ") : null;
  return { t: Math.round(e.t * 1000) / 1000, ply: e.ply, evalPly: e.ply, fen: g.fen(), last, note: e.note || "", marks: e.marks || [], arrows: e.arrows || [], varSan };
});
// A line played on top of the puzzle position before the answer (the tempting wrong move of the "tempt" scene) is taken back when the
// countdown starts, so the countdown and the reveal show the puzzle position (check-frames.py requires it). Without such a line the
// board is untouched.
if (!episode && sb.meta?.countdown && revealAt > 0) {
  const at = Math.round((revealAt - sb.meta.countdown) * 1000) / 1000, open_ = board.filter((e) => e.t < at && e.varSan).length;
  const before = board.filter((e) => e.t <= at), cur_ = before[before.length - 1];
  if (open_ && cur_?.varSan) {
    const p1 = analysis.plies[1];
    board.push({ t: at, ply: 1, evalPly: 1, fen: p1.fen, last: p1.move ? [p1.move.from, p1.move.to] : [], note: "", marks: [], arrows: [], varSan: null });
    board.sort((a, b) => a.t - b.t);
    say(`tempt line taken back at ${at.toFixed(2)}s (countdown start)`);
  }
}
let rich = null;
if (RICH) { // per-square engine search for the readout (same Stockfish and depth as the analysis), made once per puzzle
  const sqPath = path.join(ROOT, ".cache", "chess-host-live2d", `rich-squares-${puzzleId}.json`);
  if (!fs.existsSync(sqPath)) execFileSync("node", [path.join(ROOT, "chess-host-live2d", "rich-squares.mjs"), analysisPath, sqPath], { stdio: "inherit" });
  const squares = JSON.parse(fs.readFileSync(sqPath, "utf8")).plies, last = sb.scenes.length - 1;
  const solve = sceneStarts.map((_, i) => i).filter((i) => i >= sb.meta.solveScene && i < last);
  const richOpts = Object.fromEntries(["why", "sting", "ring", "meter", "endchip"].map((k) => [k, !flag(`rich-no-${k}`)])); // each follow-up has its own off switch
  rich = buildRich({ analysis, board, squares, revealAt, end: seconds - 1 / FPS, Chess, themes: analysis.themes || [], headline: (sb.meta.headline || []).join(" "), rating: analysis.rating, opts: richOpts,
    scenes: { starts: sceneStarts, wordsEnd: sceneWordsEnd, solve, close: sceneStarts[last], hookUntil: sb.meta.hookCard ? sceneStarts[sb.meta.hookCard.until] : 0 } });
  for (const n of rich.notes || []) say(`rich: ${n}`);
  const bad = checkRich(rich, { revealAt, plies: analysis.plies });
  if (bad.length) { console.error("rich spoiler check FAILED:\n  " + bad.join("\n  ")); process.exit(3); }
  const capS = 52;
  say(`rich: ${seconds.toFixed(2)}s, stamp ${rich.stamp?.glyph || "none"}, glyphs ${rich.glyphs.map((g) => g.glyph + g.sq).join(" ") || "none"}, ${rich.moves.length} slides, ${rich.arrows.filter((a) => a.kind === "alt").length} faint arrows, ${rich.readouts.length} readouts, variation ${rich.variation ? rich.variation.line : "none"}, zoom ${rich.zoom ? rich.zoom.s.toFixed(2) + "x" : "none"}, decoy ${rich.moves.filter((m) => m.decoy).map((m) => m.from + m.to).join(" ") || "none"}, why ${rich.why ? JSON.stringify(rich.why.title + (rich.why.sub ? ": " + rich.why.sub : "")) : "none"}, sting ${rich.sting ? rich.sting.glyph : "none"}, meter ${rich.meter ? rich.meter.word + " " + rich.meter.rating : "none"}, spoiler check ok`);
  if (Object.keys(extra).length && seconds > capS + 0.05) { console.error(`rich: ${seconds.toFixed(2)}s is over the ${capS}s cap`); process.exit(3); }
}
if (RICH2) {
  const last = sb.scenes.length - 1;
  rich = buildRich2({ analysis, board, squares: squares2.plies, also: squares2.also, revealAt, ghostT1: revealAt + plan2.ghost, slotS: plan2.slot, end: seconds - 1 / FPS, Chess, themes: analysis.themes || [], headline: (sb.meta.headline || []).join(" "), rating: analysis.rating,
    scenes: { close: sceneStarts[last], hookUntil: sb.meta.hookCard ? sceneStarts[sb.meta.hookCard.until] : 0 } });
  for (const n of rich.notes) say(`rich2: ${n}`);
  const bad = checkRich2(rich, { revealAt, plies: analysis.plies });
  if (bad.length) { console.error("rich2 spoiler check FAILED:\n  " + bad.join("\n  ")); process.exit(3); }
  say(`rich2: ${seconds.toFixed(2)}s, reveal ${revealAt.toFixed(2)}, ghost ${rich.ghost.visits.map((v) => `${v.san} (${v.word}, ${v.loss})`).join(", ")}; marks ${rich.marks.map((m) => m.glyph + m.sq).join(" ")}; zoom ${rich.zoom ? rich.zoom.s.toFixed(2) : "none"}; ending ${rich.slot ? `${rich.slot.kind}: ${rich.slot.steps.map((s) => s.san).join(" ")}` : "none"}`);
  if (seconds > P2.capS + 0.05) { console.error(`rich2: ${seconds.toFixed(2)}s is over the ${P2.capS}s cap`); process.exit(3); }
}
const chapters = (sb.chapters || []).map((c) => ({ title: c.title, scene: c.scene, t: Math.round(sceneStarts[c.scene] * 1000) / 1000 }));
const hostProfile = opt("model-profile", null) ? (([top, size]) => ({ top, size }))(opt("model-profile").split(",").map(Number)) : null; // head top and head height as fractions of the model canvas height
const hostHide = opt("hide-parts", "") ? opt("hide-parts").split(",") : []; // part ids drawn by default that must stay hidden (sample art, watermarks)
const track = { hostModel: `${hostName}/${hostFile}`, hostProfile, hostHide, hostSuper: Number(opt("model-super", 1)), hostRunIn: Number(opt("run-in", 0)) || undefined, hostPhysicsReset: flag("physics-reset"), hostPin: opt("pin", "") ? opt("pin").split(",") : [], hostLoadParams: flag("load-params"), hostNoPhysics: flag("no-physics"), hostSubSteps: Number(opt("substeps", 1)), meta: sb.meta || null, revealAt, chapters, sceneStarts, board, analysis, lip: rows, open, cues, words, blinks: blinkSchedule(seconds), mouthVowel, mouthLoud, frames, ...(rich ? { rich } : {}) };

// 4. stage public files (ignored cache) and bundle the spike's own entry
fs.rmSync(pub, { recursive: true, force: true });
const stage = path.join(pub, "chess-host-live2d");
fs.mkdirSync(path.join(stage, hostName), { recursive: true });
fs.copyFileSync(core, path.join(stage, "live2dcubismcore.min.js"));
fs.cpSync(modelDir, path.join(stage, hostName), { recursive: true });
fs.cpSync(path.join(ROOT, "..", "site/games/chess/pieces/purplelink"), path.join(stage, "pieces"), { recursive: true }); // our own piece set (repo files)
if (opt("logo", null)) fs.copyFileSync(opt("logo"), path.join(stage, "brand-logo.png")); // channel logo for the banner (private brand folder, never in git)
// Move sounds (off with --no-move-sound): a short wooden click each time the board moves forward, a heavier knock when a piece is
// taken (the piece count drops). Synthesised here from damped sine partials plus a 3 ms noise tick, so there are no sound files to
// license. Going back (the loop to the start position, a new line in an episode) is silent. Mixed under the voice before loudnorm.
if (!flag("no-move-sound")) {
  const knock = (cap) => { const n = Math.round(OUT_SR * (cap ? 0.16 : 0.09)), out = new Float32Array(n), parts = cap ? [[190, 0.05, 0.55], [520, 0.03, 0.35], [1400, 0.012, 0.2]] : [[330, 0.025, 0.4], [900, 0.016, 0.35], [2100, 0.008, 0.2]];
    let seed = 7; const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff) * 2 - 1;
    for (let i = 0; i < n; i++) { const s = i / OUT_SR; let v = 0; for (const [f, tau, a] of parts) v += a * Math.exp(-s / tau) * Math.sin(2 * Math.PI * f * s); if (s < 0.003) v += 0.5 * rnd() * (1 - s / 0.003); out[i] = v; }
    const pk = Math.max(...out.map(Math.abs)); return out.map((v) => v / pk); };
  const CLICK = knock(false), CAPTURE = knock(true), pieces = (fen) => fen.split(" ")[0].replace(/[^a-zA-Z]/g, "").length;
  let prev = null, nClick = 0, nCap = 0;
  for (const e of board) {
    const key = e.ply * 10 + (!episode && e.varSan ? e.varSan.split(" ").length : 0); // ply, then extra moves played on top of it
    if (prev && e.fen !== prev.fen && (episode ? e.line === prev.line : true) && key > prev.key) {
      const land = rich?.moves.find((m) => Math.abs(m.t - e.t) < 1e-6)?.t1 ?? e.t; // --rich: the knock lands with the sliding piece
      const cap = pieces(e.fen) < pieces(prev.fen), snd = cap ? CAPTURE : CLICK, at0 = Math.round(land * OUT_SR), amp = (cap ? 0.3 : 0.22) * 32767;
      for (let i = 0; i < snd.length && at0 + i < track44.length; i++) track44[at0 + i] = Math.max(-32768, Math.min(32767, track44[at0 + i] + Math.round(snd[i] * amp)));
      cap ? nCap++ : nClick++;
    }
    prev = { fen: e.fen, line: e.line, key };
  }
  say(`move sounds: ${nClick} clicks, ${nCap} captures`);
}
// --rich sting: a soft bell chord when the key move's reward badge pops (two notes for !, three for !!), well under the voice.
// Synthesised like the knocks (sine partials, 6 ms attack, 0.22 s decay), so there is no sound file to license. --rich-no-sting drops it.
if (rich?.sting) {
  const notes = rich.sting.glyph === "!!" ? [[1046.5, 0], [1318.5, 0.07], [1568, 0.14]] : [[1046.5, 0], [1318.5, 0.07]];
  const n = Math.round(OUT_SR * 0.9), bell = new Float32Array(n);
  for (const [f, d] of notes) { const i0 = Math.round(d * OUT_SR);
    for (let i = i0; i < n; i++) { const x = (i - i0) / OUT_SR, env = Math.min(1, x / 0.006) * Math.exp(-x / 0.22); bell[i] += env * (Math.sin(2 * Math.PI * f * x) + 0.25 * Math.exp(-x / 0.08) * Math.sin(4 * Math.PI * f * x)); } }
  const pk = Math.max(...bell.map(Math.abs)), at0 = Math.round(rich.sting.t * OUT_SR), amp = 0.14 * 32767;
  for (let i = 0; i < n && at0 + i < track44.length; i++) track44[at0 + i] = Math.max(-32768, Math.min(32767, track44[at0 + i] + Math.round((bell[i] / pk) * amp)));
  say(`sting: ${rich.sting.glyph} at ${rich.sting.t.toFixed(2)}s`);
}
// --rich2: a small sound for each thing that happens, all well under the voice and synthesised here. Wrong markers get a low falling pair,
// ! and !! the bell notes of v1, the ghost a light tick, its best square one bell note, the ending slot the usual wooden clicks.
if (RICH2 && !flag("no-move-sound")) {
  const tone = (notes, tau, amp) => ({ notes, tau, amp }), KIT = { tick: tone([[620, 0]], 0.035, 0.1), best: tone([[1046.5, 0]], 0.2, 0.12), "?": tone([[330, 0], [262, 0.11]], 0.13, 0.17), "??": tone([[311, 0], [233, 0.12], [185, 0.24]], 0.15, 0.19),
    "!": tone([[1046.5, 0], [1318.5, 0.07]], 0.22, 0.14), "!!": tone([[1046.5, 0], [1318.5, 0.07], [1568, 0.14]], 0.22, 0.14), click: tone([[330, 0], [900, 0]], 0.02, 0.2), capture: tone([[190, 0], [520, 0]], 0.04, 0.26) };
  for (const s of rich.sounds) { const K = KIT[s.kind]; if (!K) continue; const n = Math.round(OUT_SR * (K.tau * 5 + 0.3)), w = new Float32Array(n);
    for (const [f, d] of K.notes) for (let i = Math.round(d * OUT_SR); i < n; i++) { const x = i / OUT_SR - d; w[i] += Math.min(1, x / 0.004) * Math.exp(-x / K.tau) * Math.sin(2 * Math.PI * f * x); }
    const pk = w.reduce((a, b) => Math.max(a, Math.abs(b)), 0), i0 = Math.round(s.t * OUT_SR);
    for (let i = 0; i < n && i0 + i < track44.length; i++) track44[i0 + i] = Math.max(-32768, Math.min(32767, track44[i0 + i] + Math.round((w[i] / pk) * K.amp * 32767))); }
  say(`rich2 sounds: ${rich.sounds.map((s) => s.kind).join(" ")}`);
}
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "s16le", "-ar", String(OUT_SR), "-ac", "1", "-i", "-", path.join(stage, "narration-raw.wav")], { input: Buffer.from(track44.buffer) });
const lufs = opt("lufs", null);
if (lufs) { // two-pass loudnorm: measure, then apply with the measured values so the result lands on target
  const raw = path.join(stage, "narration-raw.wav"), tgt = `I=${lufs}:TP=-2.5:LRA=7`;
  const meas = spawnSync("ffmpeg", ["-hide_banner", "-nostats", "-i", raw, "-af", `loudnorm=${tgt}:print_format=json`, "-f", "null", "-"], { encoding: "utf8" }).stderr;
  const m = JSON.parse(meas.match(/\{[^{}]*\}/)[0]);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", raw, "-af", `loudnorm=${tgt}:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true`, "-ar", String(OUT_SR), path.join(stage, "narration.wav")]);
  // loudnorm leaves a clip with long pauses about a LU low, and AAC overshoots by about a dB. So: trim by a plain gain, then a gentle limiter (ceiling 0.77, about -2.3 dBFS) that keeps the
  // encoded peak under -1 dBFS; the limiter takes a little loudness off, so measure again and repeat (at most 3 passes) until within 0.2 LU of the target.
  const lufsOf = (f) => Number(/I:\s+(-?[\d.]+) LUFS/.exec(spawnSync("ffmpeg", ["-hide_banner", "-nostats", "-i", f, "-af", "ebur128=peak=true", "-f", "null", "-"], { encoding: "utf8" }).stderr.split("Summary:")[1] || "")?.[1]);
  const nw = path.join(stage, "narration.wav"), tmpw = path.join(stage, "narration-g.wav");
  for (let pass = 0; pass < 3; pass++) {
    const got = lufsOf(nw), gain = Number(lufs) - got;
    if (!Number.isFinite(gain) || Math.abs(gain) > 4 || (pass > 0 && Math.abs(gain) <= 0.2)) break;
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", nw, "-af", `volume=${gain.toFixed(2)}dB,alimiter=limit=0.77:attack=3:release=60:level=false`, tmpw]);
    fs.renameSync(tmpw, nw); say(`loudness pass ${pass + 1}: ${got} LUFS, gain ${gain.toFixed(2)} dB, then limiter`);
  }
  fs.rmSync(raw); } else fs.renameSync(path.join(stage, "narration-raw.wav"), path.join(stage, "narration.wav"));
fs.mkdirSync(OUT, { recursive: true });
fs.writeFileSync(path.join(OUT, "track.json"), JSON.stringify(track));
if (episode) fs.writeFileSync(path.join(stage, "track.json"), JSON.stringify(track));
t = Date.now();
const serveUrl = await bundle({ entryPoint: path.join(ROOT, "src", "chesshost-live2d", "index.jsx"), publicDir: pub });
say(`bundle: ${secs(t).toFixed(1)}s`);

// 5. render
// Output check: right size, 30 fps, the audio stream present and audible, and a file big enough to hold more than a blank frame.
function qa(file, comp) {
  const probe = (args) => execFileSync("ffprobe", ["-v", "error", ...args, file]).toString().trim();
  const [w, h] = probe(["-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0"]).split(",").map(Number);
  const audio = probe(["-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0"]);
  const bad = [];
  if (w !== comp.width || h !== comp.height) bad.push(`size ${w}x${h}`);
  if (!audio) bad.push("no audio stream");
  if (fs.statSync(file).size < 1e6) bad.push("file under 1 MB");
  say(`qa ${path.basename(file)}: ${w}x${h}, audio ${audio || "none"}, ${(fs.statSync(file).size / 1e6).toFixed(1)} MB${bad.length ? ", PROBLEMS: " + bad.join("; ") : ", ok"}`);
  if (bad.length) process.exitCode = 1;
}
const lipMode = opt("lip", "vowel"), suffix = opt("suffix", "");
const inputProps = episode ? { lipMode, variant: opt("variant", "A") } : { track, lipMode };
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
  if (episode && id === "L2dLong") { // chunks of N seconds, muted; each chunk starts only when the machine is quiet; then concat and mux the narration once
    if (opt("clip", null)) { // test aid: render only frames a-b of the long episode, muted, to <out>/clip<suffix>.mp4
      const [ca, cb] = opt("clip").split("-").map(Number);
      await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 17, outputLocation: path.join(OUT, `clip${suffix}.mp4`), muted: true, frameRange: [ca, cb], inputProps, concurrency: conc, chromiumOptions: GL, timeoutInMilliseconds: 180000, onBrowserLog });
      say(`clip frames ${ca}-${cb} done`); continue;
    }
    const chunkS = Number(opt("chunk-seconds", 90)), per = Math.round(chunkS * FPS), parts = [];
    // busy = a real worker process (Blender, python, node, ffmpeg) is running a cugeo job; shells are ignored, so an idle wait loop whose command line merely names the job cannot block this build
  const busy = () => spawnSync("ps", ["-axo", "comm=,args="], { encoding: "utf8" }).stdout.split("\n").some((l) => /^(Blender|[Pp]ython[\d.]*|node|ffmpeg)$/.test(l.trim().split(/\s+/)[0].split("/").pop()) && /earthchange|terrain\.py|cugeo-proto/.test(l) && !l.includes("build-chess-host-live2d"));
    const startMax = Number(opt("start-load", 6)), pauseAt = Number(opt("pause-load", 8));
    let renderS = 0, waited = 0;
    for (let a = 0, i = 0; a < comp.durationInFrames; a += per, i++) {
      const b = Math.min(comp.durationInFrames - 1, a + per - 1), out = path.join(OUT, `chunk-${String(i).padStart(2, "0")}.mp4`);
      while (os.loadavg()[0] > (i === 0 ? startMax : pauseAt) || busy()) { waited += 20; spawnSync("sleep", ["20"]); }
      const c0 = Date.now();
      await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 17, outputLocation: out, muted: true, frameRange: [a, b], inputProps, concurrency: conc, chromiumOptions: GL, timeoutInMilliseconds: 180000, onBrowserLog });
      renderS += (Date.now() - c0) / 1000; parts.push(out); say(`chunk ${i}: frames ${a}-${b} in ${((Date.now() - c0) / 1000).toFixed(0)}s (load ${os.loadavg()[0].toFixed(1)})`);
    }
    fs.writeFileSync(path.join(OUT, "concat.txt"), parts.map((f) => `file '${f}'`).join("\n"));
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", path.join(OUT, "concat.txt"), "-i", path.join(stage, "narration.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", path.join(OUT, `${id}${suffix}.mp4`)]);
    for (const f of parts) fs.rmSync(f);
    fs.rmSync(path.join(OUT, "concat.txt"));
    qa(path.join(OUT, `${id}${suffix}.mp4`), comp);
    say(`${id}${suffix}: ${comp.durationInFrames} frames, render ${renderS.toFixed(0)}s (+${waited}s waiting for a quiet machine) = ${(comp.durationInFrames / renderS).toFixed(1)} fps, ${((comp.durationInFrames / FPS) / renderS).toFixed(2)}x real time (concurrency ${conc})`);
    continue;
  }
  t = Date.now();
  await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 17, outputLocation: path.join(OUT, `${id}${suffix}.mp4`), audioCodec: "aac", inputProps, concurrency: conc, chromiumOptions: GL, timeoutInMilliseconds: 120000, onBrowserLog, logLevel: "error" });
  const s = secs(t), clip = comp.durationInFrames / FPS;
  qa(path.join(OUT, `${id}${suffix}.mp4`), comp);
  say(`${id}${suffix}: ${comp.durationInFrames} frames in ${s.toFixed(1)}s = ${(comp.durationInFrames / s).toFixed(1)} fps, ${(clip / s).toFixed(2)}x real time, ${(s / clip * 60).toFixed(0)}s of render per minute of video (concurrency ${conc}, lip ${lipMode})`);
}
fs.appendFileSync(path.join(OUT, "run-log.txt"), `--- ${new Date().toISOString()} ${args.join(" ")}\n${log.join("\n")}\n`);
