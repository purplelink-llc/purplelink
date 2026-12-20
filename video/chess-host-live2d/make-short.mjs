// One command: puzzle id + script in, a checked 1080x1920 Short out. Any failed check makes the command exit 1.
//   node chess-host-live2d/make-short.mjs --puzzle QsWIr --script ~/.purplelink/chess-host/shorts/short-01/script.json [--voice af_sarah] [--max-load 8]
// The script (private, outside the repo) is plain JSON:
//   { "hook": "Can you find mate in two?", "setup": "...", "hold": 2, "teaser": true (optional, old format only: final position during the hook; refused with the hook card, it gives the answer away), "headline": ["optional", "lines"], "chip": true,
//     "solve": [ { "text": "...", "events": [ { "on": "words spoken", "ply": 2, "arrows": [["h6","g7"]], "marks": ["g7"] } ] } ],
//     "close": "..." }
//   Optional "boardLine": "Now, the board." adds that stock line as its own scene between hook and setup, so the shared
//   voice store replays it every day (fixed wording: never edit it per Short). --charlotte narrates with ElevenLabs
//   Charlotte (the storyboard voice en-AU-NatashaNeural, same hash as the episodes) instead of local Kokoro.
//   Optional "intro": a stock greeting spoken first ("Welcome back to the daily puzzle."), its own scene, fixed wording.
//   Optional "hint": a per-puzzle hint spoken after the setup; the countdown hold then follows the hint instead of the setup.
//   Optional "tempt": { "text": "You might try ... But ..., and ...", "events": [{ "on": "...", "ply": 1, "play": ["uci", ...] }] }: the
//   tempting wrong move and its refutation (chess-host-live2d/decoys.mjs), its own scene after the hint and right before the countdown,
//   played on top of the puzzle position; the build puts the board back at the puzzle position when the countdown starts.
//   Optional "stakes": a line spoken before the hook question (what is at stake), its own scene. "countdown": seconds of
//   visible countdown over the board right before the first solve scene (the setup hold becomes countdown - 0.4 s gap).
//   The hook question is drawn over the board from frame 0 to the end of the hook, and again during the close, so the last
//   frame matches the first and the Short loops ("hookCard": false turns that off).
// ply 1 is the puzzle position; ply 2 the first move of the solver. An event fires when its phrase starts in the narration.
// The engine card stays hidden until the first solve scene starts. Output goes next to the script (out/), never into the repo.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url)), VIDEO = path.resolve(HERE, "..");
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const home = (p) => p.replace(/^~/, os.homedir());
const id = opt("puzzle"), scriptPath = opt("script") && path.resolve(home(opt("script")));
if (!id || !scriptPath) { console.error("usage: make-short.mjs --puzzle <id> --script <script.json> [--voice af_sarah] [--selector year.json] [--max-load 8]"); process.exit(2); }
const selector = path.resolve(home(opt("selector", "~/.purplelink/chess-host/puzzle-selector/year.json")));
const PY = path.resolve(home(opt("py", "~/.purplelink/chess-host/venv/bin/python")));
const dir = path.dirname(scriptPath), outDir = path.join(dir, "out");
const entry = JSON.parse(fs.readFileSync(selector, "utf8")).find((e) => e.id === id);
if (!entry) { console.error(`puzzle ${id} is not in ${selector}`); process.exit(2); }
const script = JSON.parse(fs.readFileSync(scriptPath, "utf8"));
const fail = (m) => { console.error("FAIL: " + m); process.exit(1); };

// 1. script -> storyboard
const mate = entry.ends_in_mate, nOwn = Math.ceil(entry.solution_san.length / 2), words = ["", "one", "two", "three", "four", "five"];
const lastPly = entry.uci.split(" ").length;
const headline = script.headline || [`${entry.side} to move.`, ...(mate ? [`Mate in ${words[nOwn]}.`] : [])];
if (!script.hook || !script.setup || !script.solve?.length || !script.close) fail("script needs hook, setup, solve[] and close");
// Frame 0 and the last frame both show the puzzle's start position (ply 1): the loop matches and nothing is given away.
// The old final-position teaser only with "teaser": true and "hookCard": false.
const loop = script.hookCard !== false;
if (loop && script.teaser === true) fail("teaser: true shows the answer under the hook card; drop it or set hookCard: false");
const teaser = script.teaser === true || (!loop && script.teaser !== false);
const tease = teaser ? [{ at: 0, ply: lastPly }] : [{ at: 0, ply: 1 }];
const countdown = Number(script.countdown || 0), GAP = 0.4, BEAT = 0.4, SEEN = 0.6; // BEAT: pause before the tempt; SEEN: the refutation stays up before the countdown
const tempt = script.tempt?.text ? script.tempt : null;
if (tempt && (tempt.events || []).some((e) => e.ply !== 1 || !(e.play || []).length)) fail("tempt events must be ply 1 with moves to play on top of it");
const preHold = countdown ? Math.max(0, countdown - GAP) : (script.hold ?? 2.0); // the hold that carries the countdown, on the last scene before the answer
const scenes = [
  ...(script.intro ? [{ narration: script.intro, hold: 0, cues: [{ at: 0.1, expr: "smile", dur: 1.4 }], board: tease }] : []),
  ...(script.stakes ? [{ narration: script.stakes, hold: 0, cues: [], board: tease }] : []),
  { narration: script.hook, hold: 0, cues: [{ at: 0.1, expr: "smile", dur: 1.4 }], board: teaser ? [{ at: 0, ply: lastPly }, { atEnd: true, ply: 1 }] : [{ at: 0, ply: 1 }] },
  ...(script.boardLine ? [{ narration: script.boardLine, hold: 0, cues: [], board: [{ at: 0, ply: 1 }] }] : []),
  { narration: script.setup, hold: script.hint ? 0 : tempt ? BEAT : preHold, cues: [], board: [{ at: 0, ply: 1 }] },
  ...(script.hint ? [{ narration: script.hint, hold: tempt ? BEAT : preHold, cues: [], board: [{ at: 0, ply: 1 }] }] : []),
  ...(tempt ? [{ narration: tempt.text, hold: preHold + SEEN, cues: [], board: [{ at: 0, ply: 1 }, ...tempt.events.map((e) => ({ note: "", ...e }))] }] : []),
  ...script.solve.map((s) => ({ narration: s.text, cues: s.cues || [], board: (s.events || []).map((e) => ({ note: "", ...e })) })),
  { narration: script.close, cues: [], board: [{ at: 0, ply: loop ? 1 : lastPly }] },
];
const hookIdx = (script.intro ? 1 : 0) + (script.stakes ? 1 : 0), solveIdx = hookIdx + (script.boardLine ? 3 : 2) + (script.hint ? 1 : 0) + (tempt ? 1 : 0);
const sbId = `chess-short-${id}`;
const charlotte = args.includes("--charlotte");
const storyboard = { id: sbId, voice: charlotte ? "en-AU-NatashaNeural" : "en-GB-SoniaNeural", rate: "-4%",
  meta: { layout: "hosttop", flip: entry.side === "Black", headline, title: headline.join(" "), sub: entry.rating ? `${entry.side} to move, rated ${entry.rating}` : `${entry.side} to move`, disclosure: "", solveScene: solveIdx,
  ...(script.hookCard === false ? {} : { hookCard: { text: script.hook, until: hookIdx + 1, from: scenes.length - 1 } }), ...(countdown ? { countdown } : {}), chip: script.chip !== false }, scenes };
const sbPath = path.join(dir, "storyboard.json");
fs.writeFileSync(sbPath, JSON.stringify(storyboard, null, 1));
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, "entry.json"), JSON.stringify(entry));
if (args.includes("--storyboard-only")) { console.log(`wrote ${sbPath} (storyboard only, nothing voiced or rendered)`); process.exit(0); }

// 2. wait for the machine to be quiet enough, then build (one render at a time)
const maxLoad = Number(opt("max-load", 8));
const load = () => Number(os.loadavg()[0]);
while (load() > maxLoad) { console.log(`load ${load().toFixed(1)} > ${maxLoad}, waiting`); spawnSync("sleep", ["20"]); }
const t0 = Date.now();
const voice = opt("voice", "af_sarah");
const b = spawnSync("node", [path.join(VIDEO, "build-chess-host-live2d.mjs"), "--storyboard", sbPath, "--puzzle", id, ...(charlotte ? [] : ["--kokoro"]), "--lufs", "-14",
  "--concurrency", opt("concurrency", "2"), "--only", "L2dDashTall", "--out", outDir],
  { cwd: VIDEO, env: { ...process.env, KOKORO_VOICE: voice }, encoding: "utf8", maxBuffer: 1 << 28 });
fs.writeFileSync(path.join(outDir, "run-log.txt"), (b.stdout || "") + (b.stderr || ""));
const wall = (Date.now() - t0) / 1000;
if (b.status !== 0) fail(`build exited ${b.status}; see ${path.join(outDir, "run-log.txt")}`);
const fps = /L2dDashTall: (\d+) frames in ([\d.]+)s/.exec(b.stdout || "");

// 3. checks (python-chess, pixels, loudness); all must pass
const c = spawnSync(PY, [path.join(HERE, "check-short.py"), "--entry", path.join(outDir, "entry.json"), "--track", path.join(outDir, "track.json"), "--mp4", path.join(outDir, "L2dDashTall.mp4")], { encoding: "utf8" });
const rows = (c.stdout || "").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
for (const r of rows) console.log(`${r.ok ? "ok  " : "FAIL"} ${r.name}: ${r.detail}`);
const summary = { id, voice, wall_s: Math.round(wall), render_s: fps ? Number(fps[2]) : null, frames: fps ? Number(fps[1]) : null, pass: c.status === 0, checks: rows };
fs.writeFileSync(path.join(outDir, "checks.json"), JSON.stringify(summary, null, 1));
console.log(`${id}: ${summary.pass ? "PASS" : "FAILED"} (${rows.filter((r) => r.ok).length}/${rows.length} checks, ${summary.wall_s}s wall)`);
process.exit(summary.pass ? 0 : 1);
