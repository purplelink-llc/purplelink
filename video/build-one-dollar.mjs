// node build-one-dollar.mjs [--date YYYY-MM-DD] [--out DIR] [--stats-file FILE] [--skip-narrate] [--no-bed] [--stills 2,9]
// The daily live-counter Short for The One Dollar Experiment (purplelink.llc/labs/one-dollar), 1080x1920, about 20 s.
// Facts come only from the public stats endpoint (src/onedollar/script.js refuses any number that is not in it). Narration is
// ElevenLabs Charlotte on eleven_v4 (narrate.py, eleven_only: it stops rather than use another voice), with the AI-voice label
// burned in. The page is captured headless (capture-one-dollar.py: no ?qa=1, no clicks). A low trend bed goes under it
// (audio.mjs addTrendBed). Output: /Volumes/Archive HDD/Video/purplelink-out/one-dollar/<date>/ (the disk must be mounted).
// Nothing here uploads, posts or schedules anything.
import fs from "node:fs";
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { buildScenes, checkScenes, dayNumber, pickStats, URL_TEXT } from "./src/onedollar/script.js";
import { addTrendBed, measureLufs } from "./audio.mjs";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const flag = (n) => args.includes(`--${n}`);
const PY = fs.existsSync("/Library/Frameworks/Python.framework/Versions/3.12/bin/python3") ? "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" : "python3";
const STATS_URL = "https://purplelink.llc/.netlify/functions/one-dollar?stats";
const FPS = 30, SR = 44100, LEAD = 0.45, GAP = 0.3, TAIL = 3.2, GL = { gl: "angle" };
const date = opt("date", new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" }));
const VIDEO_ROOT = "/Volumes/Archive HDD/Video";
if (!opt("out") && !fs.existsSync(VIDEO_ROOT)) { console.error(`${VIDEO_ROOT} is not mounted: stopping (video output lives on the Archive HDD)`); process.exit(3); }
const OUT = path.resolve(opt("out", path.join(VIDEO_ROOT, "purplelink-out", "one-dollar", date)));
fs.mkdirSync(OUT, { recursive: true });
const log = [];
const say = (m) => { console.log(m); log.push(m); };
const id = `one-dollar-${date}`;

// 1. stats and script
const raw = opt("stats-file") ? JSON.parse(fs.readFileSync(path.resolve(opt("stats-file")), "utf8"))
  : await (async () => { const r = await fetch(STATS_URL, { headers: { "user-agent": "purplelink-video-bot" } }); if (!r.ok) throw new Error(`stats HTTP ${r.status}`); return r.json(); })();
const stats = pickStats(raw), day = dayNumber(date);
const sceneDefs = buildScenes(stats, day);
const problems = checkScenes(sceneDefs, stats, day);
if (problems.length) { console.error(`script check failed:\n${problems.join("\n")}`); process.exit(2); }
fs.writeFileSync(path.join(OUT, "stats.json"), JSON.stringify({ fetched: new Date().toISOString(), source: STATS_URL, used: stats }, null, 1));
const narrationText = sceneDefs.map((s) => s.narration).join(" ");
fs.writeFileSync(path.join(OUT, "narration.txt"), narrationText + "\n");
say(`day ${day} ${date}: ${JSON.stringify(stats)}`);
say(`narration: ${narrationText}`);

// 2. narration (Charlotte only)
const sbPath = path.join(ROOT, ".cache", `${id}-storyboard.json`);
fs.mkdirSync(path.dirname(sbPath), { recursive: true });
fs.writeFileSync(sbPath, JSON.stringify({ id, voice: "ines-charlotte", rate: "0%", eleven_only: true, scenes: sceneDefs.map((s) => ({ narration: s.narration })) }));
if (!flag("skip-narrate")) execFileSync(PY, [path.join(ROOT, "narrate.py"), sbPath], { stdio: "inherit" });
const timing = JSON.parse(fs.readFileSync(path.join(ROOT, ".cache", id, "timing.json"), "utf8"));
const engines = [...new Set(timing.scenes.map((s) => s.engine))];
say(`narration engines: ${engines.join(", ")}`);
if (engines.some((e) => !/eleven/i.test(String(e)))) { console.error("a scene was not narrated by ElevenLabs: stopping"); process.exit(2); }

// 3. one audio track, scene starts, caption words
const decode = (file) => { const b = execFileSync("ffmpeg", ["-loglevel", "error", "-i", file, "-ac", "1", "-ar", String(SR), "-f", "s16le", "-"], { maxBuffer: 1 << 28 }); return new Int16Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)); };
const parts = [new Int16Array(Math.round(LEAD * SR))], starts = {}, words = [];
let at = LEAD;
for (const sc of timing.scenes) {
  const def = sceneDefs[sc.index], pcm = decode(path.join(ROOT, ".cache", id, "audio", `scene-${sc.index}.mp3`));
  starts[def.key] = at;
  const toks = def.narration.split(/\s+/);
  if (def.key === "url") { // captions show the written URL, not the spoken spelling
    const lead = ["Follow", "along", "at"], dur = pcm.length / SR;
    const t3 = sc.words[2] ? sc.words[2].end : dur * 0.3;
    lead.forEach((w, k) => { const sw = sc.words[k]; words.push({ word: w, start: sw.start + at, end: sw.end + at }); });
    words.push({ word: `${URL_TEXT}.`, start: t3 + at, end: dur + at });
  } else {
    const same = toks.length === sc.words.length;
    sc.words.forEach((w, k) => words.push({ word: same ? toks[k] : w.word, start: w.start + at, end: w.end + at }));
  }
  parts.push(pcm, new Int16Array(Math.round(GAP * SR)));
  at += pcm.length / SR + GAP;
}
parts.push(new Int16Array(Math.round(TAIL * SR)));
const all = new Int16Array(parts.reduce((n, p) => n + p.length, 0)); { let o = 0; for (const p of parts) { all.set(p, o); o += p.length; } }
const seconds = all.length / SR, frames = Math.round(seconds * FPS);
say(`duration ${seconds.toFixed(1)} s (${frames} frames); scene starts ${JSON.stringify(Object.fromEntries(Object.entries(starts).map(([k, v]) => [k, +v.toFixed(2)])))}`);
if (seconds < 12 || seconds > 32) { console.error(`duration ${seconds.toFixed(1)} s is outside the 15-30 s target band`); process.exit(2); }

// 4. staging: fonts, narration at -16 LUFS, page capture
const pub = path.join(ROOT, ".cache", "public-one-dollar");
fs.rmSync(pub, { recursive: true, force: true });
fs.mkdirSync(path.join(pub, "onedollar"), { recursive: true });
fs.mkdirSync(path.join(pub, "fonts"), { recursive: true });
const brand = JSON.parse(fs.readFileSync(path.join(ROOT, "brand.json"), "utf8"));
for (const f of Object.values(brand.fonts)) fs.copyFileSync(path.resolve(ROOT, f.file), path.join(pub, "fonts", path.basename(f.file)));
const rawWav = path.join(pub, "onedollar", "narration-raw.wav"), narr = path.join(pub, "onedollar", "narration.wav");
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "s16le", "-ar", String(SR), "-ac", "1", "-i", "-", rawWav], { input: Buffer.from(all.buffer) });
{ const { i } = measureLufs(rawWav); // two-pass loudnorm to -16 LUFS, true peak -1.5 dB
  const meas = spawnSync("ffmpeg", ["-hide_banner", "-nostats", "-i", rawWav, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], { encoding: "utf8" }).stderr;
  const m = JSON.parse(meas.match(/\{[^{}]*\}/)[0]);
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", rawWav, "-af", `loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true`, "-ar", String(SR), narr]);
  say(`narration ${i.toFixed(1)} LUFS in, -16 LUFS target (loudnorm)`); }
fs.rmSync(rawWav);
const remotionChrome = (() => { const base = path.join(ROOT, "node_modules", ".remotion", "chrome-headless-shell"); try { const d = fs.readdirSync(base).find((x) => x.startsWith("mac")); const dd = fs.readdirSync(path.join(base, d)).find((x) => x.startsWith("chrome-headless-shell")); return path.join(base, d, dd, "chrome-headless-shell"); } catch { return null; } })();
const shotFile = path.join(pub, "onedollar", "page.png");
const capArgs = [path.join(ROOT, "capture-one-dollar.py"), shotFile];
if (process.env.PLAYWRIGHT_CHROME || remotionChrome) capArgs.push("--chrome", process.env.PLAYWRIGHT_CHROME || remotionChrome);
const shotAspect = Number(execFileSync(PY, capArgs, { encoding: "utf8" }).trim().split("\n").at(-1));
fs.copyFileSync(shotFile, path.join(OUT, `${id}-page.png`));
say(`page captured (aspect ${shotAspect.toFixed(3)})`);

// 5. render
const track = { stats, day, starts, words: words.filter((w) => w.start < starts.url - 0.05), shot: "onedollar/page.png", shotAspect, url: URL_TEXT, disclosure: "AI-generated voice", frames };
const serveUrl = await bundle({ entryPoint: path.join(ROOT, "src", "onedollar", "index.jsx"), publicDir: pub });
const inputProps = { track };
const comp = await selectComposition({ serveUrl, id: "OneDollar", inputProps, chromiumOptions: GL });
const stills = opt("stills", "");
if (stills) {
  for (const s of stills.split(",")) await renderStill({ composition: comp, serveUrl, output: path.join(OUT, "stills", `${id}-${s}s.png`), inputProps, frame: Math.round(Number(s) * FPS), chromiumOptions: GL, timeoutInMilliseconds: 120000 });
  say(`stills ${stills}`);
} else {
  const file = path.join(OUT, `${id}.mp4`), tmp = path.join(OUT, `${id}.render.mp4`);
  const t = Date.now();
  await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 18, outputLocation: tmp, audioCodec: "aac", inputProps, concurrency: Number(opt("concurrency", 4)), chromiumOptions: GL, timeoutInMilliseconds: 180000, logLevel: "error" });
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", tmp, "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", file]);
  fs.rmSync(tmp, { force: true });
  if (!flag("no-bed")) say(addTrendBed(file, id, { bedDb: -20 }));
  const probe = (a) => execFileSync("ffprobe", ["-v", "error", ...a, file]).toString().trim();
  const [w, h] = probe(["-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0"]).split(",").map(Number);
  say(`qa: ${w}x${h}, audio ${probe(["-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0"]) || "none"}, ${(fs.statSync(file).size / 1e6).toFixed(1)} MB, ${probe(["-show_entries", "format=duration", "-of", "csv=p=0"])} s, rendered in ${((Date.now() - t) / 1000).toFixed(0)} s`);
  say(`video: ${file}`);
}
fs.appendFileSync(path.join(OUT, "run-log.txt"), `--- ${new Date().toISOString()} ${args.join(" ")}\n${log.join("\n")}\n`);
