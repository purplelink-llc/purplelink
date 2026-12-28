// node build-one-dollar.mjs [--date YYYY-MM-DD] [--data-dir DIR] [--out DIR] [--stats-file FILE] [--dry-run] [--force] [--owner-gifts N]
//                           [--skip-narrate] [--no-bed] [--stills 2,9] [--concurrency N]
// The daily Short for The One Dollar Experiment (purplelink.llc/labs/one-dollar), 1080x1920: 15-18 s on a quiet day, 25-40 s on busier
// days (renders run 30-36 s; the gate allows 16-40). --owner-gifts N (or ONE_DOLLAR_OWNER_GIFTS): how many of the gifts are the owner's own
// (default 1, the test gift); the endpoint has no owner marker, so a gift is only called a stranger's above this count.
// Day 30/50/100 retrospectives are flagged in the plan but not built.
//   1. freeze today's snapshot (integer cents) from the public stats endpoint into <data-dir>/snapshots/<date>.json; a day's snapshot is
//      written once and reused by every later run that day, so a retry never changes the numbers
//   2. classify the day (episode.js), pick the hook, motif, look and narration against the episode history, run the number guards
//   3. Charlotte on eleven_v4 (narrate.py, eleven_only), Remotion render, the trend bed
//   4. write episode.json (everything the posters need) and, unless --dry-run, the episode into <data-dir>/history.json
// Data unavailable or an inconsistent history: exit 4 (no video). Guard failure: exit 2. Disk not mounted: exit 3.
// Nothing here uploads, posts or schedules anything; video/one-dollar-daily/post_daily.py does that.
// A run with --stats-file or a --data-dir other than the Archive HDD folder is a SIMULATION: its episode.json says so and the poster refuses it.
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { execFileSync, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { planEpisode, platformTexts, snapOf, URL_TEXT } from "./src/onedollar/episode.js";
import { addTrendBed, measureLufs } from "./audio.mjs";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const flag = (n) => args.includes(`--${n}`);
const PY = fs.existsSync("/Library/Frameworks/Python.framework/Versions/3.12/bin/python3") ? "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" : "python3";
const STATS_URL = "https://purplelink.llc/.netlify/functions/one-dollar?stats";
const FPS = 30, SR = 44100, LEAD = 0.45, GAP = 0.3, GL = { gl: "angle" };
const date = opt("date", new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" }));
const VIDEO_ROOT = "/Volumes/Archive HDD/Video";
const REAL_DATA = path.join(VIDEO_ROOT, "purplelink-out", "one-dollar");
const dry = flag("dry-run"), force = flag("force");
const die = (code, msg) => { console.error(msg); process.exit(code); };
if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) die(2, `bad --date ${date}`);
if (!opt("data-dir") && !fs.existsSync(VIDEO_ROOT)) die(3, `${VIDEO_ROOT} is not mounted: stopping (video output lives on the Archive HDD)`);
const DATA = path.resolve(opt("data-dir", REAL_DATA));
const simulated = !!opt("stats-file") || DATA !== REAL_DATA;
if (opt("stats-file") && DATA === REAL_DATA) die(2, "--stats-file needs an explicit --data-dir: fabricated numbers must never reach the real snapshots or history");
const OUT = path.resolve(opt("out", path.join(DATA, date)));
const CACHE = path.join(DATA, ".cache");
const SNAPS = path.join(DATA, "snapshots"), HISTORY = path.join(DATA, "history.json");
for (const d of [OUT, CACHE, SNAPS]) fs.mkdirSync(d, { recursive: true });
const log = [];
const say = (m) => { console.log(m); log.push(m); };
const id = `one-dollar-${date}`;
const readJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, "utf8")); } catch { return d; } };
const writeJson = (f, o) => { const t = `${f}.tmp`; fs.writeFileSync(t, JSON.stringify(o, null, 1)); fs.renameSync(t, f); };
const sha = (o) => crypto.createHash("sha1").update(JSON.stringify(o)).digest("hex").slice(0, 12);

// 1. frozen snapshot of today (only the integer fields the video uses; the raw response has floats and a key)
const snapFile = path.join(SNAPS, `${date}.json`);
let frozen = fs.existsSync(snapFile), raw;
if (!frozen) {
  try {
    raw = opt("stats-file") ? JSON.parse(fs.readFileSync(path.resolve(opt("stats-file")), "utf8")) : await (async () => {
      let err;
      for (let i = 0; i < 3; i++) { try { const r = await fetch(STATS_URL, { headers: { "user-agent": "purplelink-video-bot" } }); if (!r.ok) throw new Error(`stats HTTP ${r.status}`); return await r.json(); } catch (e) { err = e; await new Promise((r) => setTimeout(r, 5000)); } }
      throw err;
    })();
    const { pickStats } = await import("./src/onedollar/script.js");
    const s = pickStats(raw);
    writeJson(snapFile, { ...snapOf(date, s), capturedAt: new Date().toISOString(), source: opt("stats-file") ? "fabricated: simulation, not for posting" : STATS_URL });
  } catch (e) { die(4, `stats unavailable (${e.message}): no video`); }
}
const snap = readJson(snapFile, null);
if (!snap) die(4, `snapshot ${snapFile} unreadable: no video`);
const rawToday = { mode: "live", visitors: snap.visitors, live: { contributors: snap.contributors, grossCents: snap.grossCents, feesCents: snap.feesCents, netCents: snap.netCents, refunds: snap.refunds } };
const snaps = fs.readdirSync(SNAPS).filter((f) => /^\d{4}-\d{2}-\d{2}\.json$/.test(f)).map((f) => readJson(path.join(SNAPS, f), null)).filter((s) => s && s.date < date);
const hist = readJson(HISTORY, { episodes: [] });
say(`${simulated ? "SIMULATION " : ""}${date}: snapshot ${frozen ? "reused (frozen earlier today)" : "frozen now"}, ${snaps.length} earlier snapshots, ${hist.episodes.length} episodes in history`);

// 2. a finished render for this exact snapshot is reused: a retry of a failed platform never re-renders
const epFile = path.join(OUT, "episode.json"), mp4 = path.join(OUT, `${id}.mp4`);
const snapHash = sha(rawToday);
let ep = readJson(epFile, null);
const reuse = !force && !flag("stills") && ep && ep.snapshotHash === snapHash && ep.render && fs.existsSync(mp4) && !!ep.simulated === simulated;
let plan;
if (reuse) { plan = ep.plan; say(`render reused: ${mp4}`); }
else {
  try { plan = planEpisode(date, rawToday, snaps, hist.episodes, { ownerGifts: Number(opt("owner-gifts", process.env.ONE_DOLLAR_OWNER_GIFTS || 1)) }); } catch (e) { die(/script check failed|no narration variant/.test(e.message) ? 2 : 4, e.message); }
}
say(`day ${plan.day}: event ${plan.event.id}, motif ${plan.motif.why}, style ${plan.style}, look ${JSON.stringify(plan.variation)}`);
say(`hook: ${plan.hook.statement} | ${plan.hook.number.value} ${plan.hook.number.label}`);
say(`narration: ${plan.narrationText}`);

if (!reuse) {
  // 3. narration (Charlotte only)
  const sbPath = path.join(CACHE, `${id}-storyboard.json`);
  fs.writeFileSync(sbPath, JSON.stringify({ id, voice: "ines-charlotte", rate: "0%", eleven_only: true, scenes: plan.scenes.map((s) => ({ narration: s.narration })) }));
  const env = { ...process.env, NARRATE_CACHE: CACHE };
  if (!flag("skip-narrate")) execFileSync(PY, [path.join(ROOT, "narrate.py"), sbPath], { stdio: "inherit", env });
  const timing = readJson(path.join(CACHE, id, "timing.json"), null);
  if (!timing) die(2, "no narration timing");
  const engines = [...new Set(timing.scenes.map((s) => s.engine))];
  say(`narration engines: ${engines.join(", ")}`);
  if (engines.some((e) => !/eleven/i.test(String(e)))) die(2, "a scene was not narrated by ElevenLabs: stopping");

  // one audio track, scene starts, caption words
  const decode = (file) => { const b = execFileSync("ffmpeg", ["-loglevel", "error", "-i", file, "-ac", "1", "-ar", String(SR), "-f", "s16le", "-"], { maxBuffer: 1 << 28 }); return new Int16Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)); };
  const parts = [new Int16Array(Math.round(LEAD * SR))], starts = {}, words = [];
  let at = LEAD;
  for (const sc of timing.scenes) {
    const def = plan.scenes[sc.index], pcm = decode(path.join(CACHE, id, "audio", `scene-${sc.index}.mp3`));
    starts[def.key] = at;
    if (def.key !== "url") { // the URL scene shows the written URL on a card instead of captions
      const toks = def.narration.split(/\s+/), same = toks.length === sc.words.length;
      sc.words.forEach((w, k) => words.push({ word: same ? toks[k] : w.word, start: w.start + at, end: w.end + at }));
    }
    parts.push(pcm, new Int16Array(Math.round(GAP * SR)));
    at += pcm.length / SR + GAP;
  }
  const bodySeconds = at;
  const lowKey = plan.quiet; // quiet, status and baseline days run 15-18 s: the tail is trimmed or padded to land there
  // busier days end on a 3.2 s hold, shortened (to 0.9 s at least) so a long narration still lands inside 40 s: on
  // 2026-12-17 a 37.1 s body plus the full hold came to 40.3 s and the day never posted
  const tail = lowKey ? Math.max(0.9, 15.6 - bodySeconds) : Math.min(3.2, Math.max(0.9, 39.9 - bodySeconds));
  parts.push(new Int16Array(Math.round(tail * SR)));
  const all = new Int16Array(parts.reduce((n, p) => n + p.length, 0)); { let o = 0; for (const p of parts) { all.set(p, o); o += p.length; } }
  const seconds = all.length / SR, frames = Math.round(seconds * FPS);
  say(`duration ${seconds.toFixed(1)} s (${frames} frames); scene starts ${JSON.stringify(Object.fromEntries(Object.entries(starts).map(([k, v]) => [k, +v.toFixed(2)])))}`);
  if (lowKey ? (seconds < 14.5 || seconds > 18.6) : (seconds < 16 || seconds > 40)) die(2, `duration ${seconds.toFixed(1)} s is outside the ${lowKey ? "15-18 s quiet-day" : "16-40 s"} band`);

  // staging: fonts, narration at -16 LUFS
  const pub = path.join(CACHE, "public-one-dollar");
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

  // 4. render. No on-screen voice label (Ben, 2026-12-16); the platform-level synthetic flags are the posters' business.
  const track = { plan, starts, words, url: URL_TEXT, frames };
  const serveUrl = await bundle({ entryPoint: path.join(ROOT, "src", "onedollar", "index.jsx"), publicDir: pub });
  const inputProps = { track };
  const comp = await selectComposition({ serveUrl, id: "OneDollar", inputProps, chromiumOptions: GL });
  const stills = opt("stills", "");
  if (stills) {
    for (const s of stills.split(",")) await renderStill({ composition: comp, serveUrl, output: path.join(OUT, "stills", `${id}-${s}s.png`), inputProps, frame: Math.round(Number(s) * FPS), chromiumOptions: GL, timeoutInMilliseconds: 120000 });
    say(`stills ${stills}`);
    fs.appendFileSync(path.join(OUT, "run-log.txt"), `--- ${new Date().toISOString()} ${args.join(" ")}\n${log.join("\n")}\n`);
    process.exit(0);
  }
  const tmp = path.join(OUT, `${id}.render.mp4`), t0 = Date.now();
  await renderMedia({ composition: comp, serveUrl, codec: "h264", crf: 18, outputLocation: tmp, audioCodec: "aac", inputProps, concurrency: Number(opt("concurrency", 4)), chromiumOptions: GL, timeoutInMilliseconds: 180000, logLevel: "error" });
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", tmp, "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", mp4]);
  fs.rmSync(tmp, { force: true });
  if (!flag("no-bed")) say(addTrendBed(mp4, id, { bedDb: -20 }));
  const probe = (a) => execFileSync("ffprobe", ["-v", "error", ...a, mp4]).toString().trim();
  const [w, h] = probe(["-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0"]).split(",").map(Number);
  const dur = Number(probe(["-show_entries", "format=duration", "-of", "csv=p=0"]));
  say(`qa: ${w}x${h}, audio ${probe(["-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0"]) || "none"}, ${(fs.statSync(mp4).size / 1e6).toFixed(1)} MB, ${dur} s, rendered in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
  ep = { render: { ok: true, width: w, height: h, seconds: dur, at: new Date().toISOString() } };
}

// 5. episode.json: everything the posters need. Platform texts keep {link:<platform>} placeholders; post_daily.py makes the hub UTM links.
const episode = { version: 1, simulated, date, day: plan.day, snapshotHash: snapHash, snapshot: snapFile, plan, video: mp4, render: ep.render, platforms: platformTexts(plan), record: plan.record, built: new Date().toISOString() };
writeJson(epFile, episode);
fs.writeFileSync(path.join(OUT, "narration.txt"), plan.narrationText + "\n");
fs.writeFileSync(path.join(OUT, "stats.json"), JSON.stringify({ source: STATS_URL, used: snap }, null, 1));
if (!dry) { // dry runs never touch the episode history (it drives anti-repetition and the duplicate guard)
  const h2 = readJson(HISTORY, { episodes: [] }), old = h2.episodes.find((e) => e.date === date);
  h2.episodes = h2.episodes.filter((e) => e.date !== date).concat([{ date, day: plan.day, event: plan.event.id, motif: plan.motif.motif, style: plan.style, ids: plan.record.ids, structure: plan.record.structure, opening: plan.record.opening, text: plan.record.text, narration: plan.narrationText, snapshot: snapFile, video: mp4, posts: old ? old.posts || {} : {}, utm: old ? old.utm || {} : {} }]).sort((a, b) => (a.date < b.date ? -1 : 1));
  writeJson(HISTORY, h2);
  say(`episode ${date} recorded in ${HISTORY}`);
} else say("dry run: history not changed");
fs.appendFileSync(path.join(OUT, "run-log.txt"), `--- ${new Date().toISOString()} ${args.join(" ")}\n${log.join("\n")}\n`);
say(`episode: ${epFile}`);
