#!/usr/bin/env python3
"""RubbleFront daily short: turn one portrait capture into a 9:16 clip under 15 s.

Input is a capture made by video/cap-v7.sh with --odds (mp4 + wav + raw log). Every caption
comes from the capture log (the game's own shot lines), never typed by hand, so the clip
cannot claim a hit or a kill the game did not roll.

    python3 make_clip.py --clip <name>.mp4 --log <name>.log --out DIR [--bed music.ogg]

Writes DIR/clip.mp4, DIR/meta.json (hook, shot captions, post captions) and DIR/qa.png
(phone-size contact sheet). Exits non-zero if a gate fails; nothing is posted here.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FPS = 30
W, H = 1080, 1920
# Layouts. The crop aspect must equal the game box aspect (1080 / game_h) or the board stretches.
# strip: hook strip on top, caption strip under the game. tall: a bigger board, a thinner hook.
LAYOUTS = {
    "strip": {"top": 260, "game_h": 1240, "crop": (110, 200, 860, 987),
              "hook_y": (92, 186), "hook_size": (76, 44)},
    "tall": {"top": 170, "game_h": 1340, "crop": (110, 160, 860, 1067),
             "hook_y": (34, 118), "hook_size": (70, 36)},
}
# Formats: geometry plus how the shot is told in the strip under the game.
FORMATS = {"strip": "strip", "bigodds": "strip", "tall": "tall", "tally": "strip"}
TOP = 260            # hook strip height (strip layout; kept for callers)
GAME_H = 1240        # game box height (1080 wide)
CROP = (110, 200, 860, 987)  # x, y, w, h in the 1024x1730 capture (about 1.26x punch-in)
CTA_Y = 1524         # call to action block, fixed so every layout clears the AI line at H - 210
TAIL = 1.2           # seconds the last frame is held under the call to action
CTA_HOLD = 3.0
MAX_LEN = 14.8
BG = (15, 19, 32)
INK = (245, 242, 255)
MUTED = (185, 178, 214)
CYAN = (43, 208, 222)
ORANGE = (255, 106, 31)
ACCENTS = {"grassland": (120, 214, 120), "snow": (150, 205, 255), "desert": (255, 184, 72),
           "ruins": CYAN}
AI_LINE = "The art is AI-generated; the game, rules and code are mine."
AI_LINE_VOICE = "Art and voice are AI-generated; the game, rules and code are mine."
CTA = "Free demo: link in bio"
SEASON = "Out now on Steam in Early Access"   # released 2026-12-25

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from crop_fit import fit_crop  # noqa: E402
from rf_lint import lint  # noqa: E402
from rf_voice import OUTRO, make_voice, spoken_intro  # noqa: E402

SHOT_RE = re.compile(
    r"^LOG Your (?P<unit>[\w ]+?) fires at the enemy (?P<target>[\w ]+?) \((?P<pct>\d+)%\): "
    r"(?P<result>.+?)\.$")
# Only the target's own cover counts. In generated battles the shooters stand on open ground, so every cover
# line after a shot is the target's; elsewhere a shot that drew return fire is skipped, since that line may be ours.
COVER_RE = re.compile(r"^LOG The (?P<what>walls|forest|sandbags) at .+ (?:reduced to rubble|are destroyed)\.$")
COVER_WORD = {"walls": "wall", "forest": "tree cover", "sandbags": "sandbag cover"}
MARK_RE = re.compile(r"^MARK (?P<name>\S+) frame (?P<frame>\d+)")


def parse_log(path: Path, gen: bool = False) -> tuple[list[dict], dict[str, list[int]]]:
    shots, marks = [], {}
    fire_frames: list[int] = []
    for line in path.read_text(errors="replace").splitlines():
        m = MARK_RE.match(line)
        if m:
            marks.setdefault(m["name"], []).append(int(m["frame"]))
            if m["name"] == "fire":
                fire_frames.append(int(m["frame"]))
            continue
        m = COVER_RE.match(line.strip())
        if m and shots and (gen or "fires back" not in shots[-1]["result"]):
            shots[-1]["broke"] = COVER_WORD[m["what"]]
            continue
        m = SHOT_RE.match(line.strip())
        if m:
            res = m["result"]
            shots.append({
                "unit": m["unit"], "target": m["target"], "pct": int(m["pct"]),
                "result": res,
                "hit": not res.startswith("miss"),
                "crit": "critical" in res,
                "kill": "destroyed" in res,
                "broke": None,
                "fire_frame": fire_frames[-1] if fire_frames else None,
            })
    return shots, marks


def words(n: int) -> str:
    return ["No", "One", "Two", "Three", "Four", "Five", "Six"][n] if n < 7 else str(n)


def art(pct) -> str:
    """Article for a spoken percentage: an 8%, an 11%, an 18%, an 80-89%; a otherwise."""
    n = int(pct)
    return "an" if n in (8, 11, 18) or 80 <= n <= 89 else "a"


def hook_options(shots: list[dict]) -> list[tuple[str, str]]:
    """Every hook that is true to this log, strongest first."""
    n = len(shots)
    kills = sum(s["kill"] for s in shots)
    misses = sum(not s["hit"] for s in shots)
    pcts = " ".join(f"{s['pct']}%" for s in shots)
    low = min(shots, key=lambda s: s["pct"])
    shot_w = "shot" if n == 1 else "shots"
    kill_w = "kill" if kills == 1 else "kills"
    # Cover first (2026-12-25): when a shot brought the target's cover down, the hook is about that.
    opts: list[tuple[str, str]] = []
    fell = next((s for s in shots if s["broke"] and not s["hit"]), None)
    if fell:
        after = shots[shots.index(fell) + 1:]
        opts.append(("A miss can still break their cover.", f"{fell['pct']}% shot. Watch the {fell['broke']}."))
        opts.append((f"Missed the {fell['target']}. Took the {fell['broke']}.", pcts))
        if after and after[0]["hit"] and after[0]["target"] == fell["target"]:
            opts.append(("The first shot missed. It still mattered." if shots[0] is fell
                         else "That miss still mattered.", pcts))
        return opts
    fell = next((s for s in shots if s["broke"]), None)
    if fell:
        opts.append(("Cover, until it stops being cover.", pcts))
        opts.append((f"Down goes the {fell['target']}'s {fell['broke']}.", pcts))
        return opts
    if kills and kills == n:
        opts.append(("One shot. One kill." if n == 1 else f"{words(n)} shots. {words(kills)} kills.", pcts))
    elif kills:
        opts.append((f"{words(n)} {shot_w}. {words(kills)} {kill_w}.", pcts))
    if low["hit"] and low["pct"] <= 45:
        opts.append((f"{art(low['pct']).capitalize()} {low['pct']}% shot.", "Watch it land."))
    missed = [s for s in shots if not s["hit"]]
    if missed and max(s["pct"] for s in missed) >= 75:
        hi = max(missed, key=lambda s: s["pct"])
        opts.append((f"{hi['pct']}% and it missed.", "The dice are the game's own."))
    if any(s["crit"] for s in shots):
        opts.append(("A critical hit.", pcts))
    if kills:
        last = [s for s in shots if s["kill"]][-1]
        opts.append((f"The enemy {last['target']} goes down.", pcts))
    opts.append((f"Would you take {art(shots[0]['pct'])} {shots[0]['pct']}% shot?", pcts))
    opts.append(("Every roll is real.", pcts))
    if misses == 0 and n > 1:
        opts.append((f"{words(n)} shots. No misses.", pcts))
    opts.append((f"{words(n)} {shot_w}. Real odds.", pcts))
    seen, out = set(), []
    for o in opts:
        if o[0] not in seen:
            seen.add(o[0])
            out.append(o)
    return out


def make_hook(shots: list[dict], pick: int = 0) -> tuple[str, str]:
    """Two short lines, both true to the log. pick rotates through the true options."""
    opts = hook_options(shots)
    return opts[pick % len(opts)]


def stamp(s: dict) -> str:
    if not s["hit"]:
        return "COVER GONE" if s["broke"] else "MISS"
    if s["kill"]:
        return "DESTROYED"
    return "CRITICAL HIT" if s["crit"] else "HIT"


def shot_caption(s: dict) -> str:
    if not s["hit"]:
        out = "miss"
    elif s["kill"]:
        out = "critical, destroyed" if s["crit"] else "destroyed"
    else:
        out = "critical hit" if s["crit"] else "hit"
    if s["broke"]:
        out += f", but the {s['broke']} is down" if not s["hit"] else f", {s['broke']} down"
    return f"{s['unit']} at {s['target']}, {s['pct']}%: {out}"


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    base = Path("/Volumes/Extreme SSD/RubbleFront/game/ui/fonts")
    return ImageFont.truetype(str(base / name), size)


def fit(d: ImageDraw.ImageDraw, text: str, name: str, size: int, room: int = W - 96):
    """Largest font up to `size` whose line fits inside the side margins."""
    while size > 28 and d.textlength(text, font=font(name, size)) > room:
        size -= 2
    return font(name, size)


def centered(d: ImageDraw.ImageDraw, y: int, text: str, f, fill) -> None:
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


CHIP = {  # state: (fill, outline, text colour); None means "use the accent"
    "pending": ((28, 33, 52), (70, 76, 104), MUTED),
    "aim": ((28, 33, 52), None, INK),
    "hit": (None, None, BG),
    "kill": (ORANGE, ORANGE, BG),
    "miss": ((28, 33, 52), (70, 76, 104), MUTED),
}


def chip_label(s: dict, state: str) -> str:
    return {"hit": f"{s['pct']}% HIT", "kill": f"{s['pct']}% KILL", "miss": f"{s['pct']}% MISS"}.get(
        state, f"{s['pct']}%")


def overlay_png(path: Path, hook: tuple[str, str] | None, caption: str | None, cta: bool,
                ai_line: str = AI_LINE, layout: dict | None = None, accent=CYAN,
                big: tuple[str, tuple] | None = None, chips: list[tuple[str, str]] | None = None) -> None:
    L = layout or LAYOUTS["strip"]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if hook:
        centered(d, L["hook_y"][0], hook[0], fit(d, hook[0], "Fraunces-SemiBold.ttf", L["hook_size"][0]), INK)
        centered(d, L["hook_y"][1], hook[1], fit(d, hook[1], "PlusJakartaSans-Bold.ttf", L["hook_size"][1]), accent)
    y0 = L["top"] + L["game_h"]
    if cta:
        centered(d, CTA_Y, "RubbleFront", font("Fraunces-SemiBold.ttf", 64), INK)
        centered(d, CTA_Y + 84, CTA, font("PlusJakartaSans-Bold.ttf", 44), ORANGE)
        centered(d, CTA_Y + 144, SEASON, font("PlusJakartaSans-Regular.ttf", 34), MUTED)
    elif big:
        centered(d, y0 + 4, big[0], font("Fraunces-SemiBold.ttf", 128 if len(big[0]) <= 9 else 96), big[1])
        if caption:
            centered(d, y0 + 156, caption, font("PlusJakartaSans-Bold.ttf", 32), MUTED)
    elif chips:
        n, gap = len(chips), 24
        cw = min(300, (W - 120 - gap * (n - 1)) // n)
        x = (W - (cw * n + gap * (n - 1))) // 2
        f = font("PlusJakartaSans-Bold.ttf", 38)
        for label, state in chips:
            fill, line, ink = CHIP[state]
            d.rounded_rectangle((x, y0 + 22, x + cw, y0 + 102), radius=18, fill=fill or accent,
                                outline=line or accent, width=4)
            tw = d.textlength(label, font=f)
            d.text((x + (cw - tw) / 2, y0 + 39), label, font=f, fill=ink)
            x += cw + gap
        if caption:
            centered(d, y0 + 124, caption, font("PlusJakartaSans-Bold.ttf", 34), INK)
    elif caption:
        centered(d, y0 + 40, caption, font("PlusJakartaSans-Bold.ttf", 42), INK)
    centered(d, H - 210, ai_line, font("PlusJakartaSans-Regular.ttf", 30), MUTED)
    img.save(path)


def run(cmd: list[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"command failed: {cmd[0]}\n{p.stderr[-1500:]}")
    return p.stderr


def loudness(path: Path) -> tuple[float, float]:
    err = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
               "-f", "null", "-"])
    i = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", err)[-1])
    tp = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)[-1])
    return i, tp


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True, type=Path)
    ap.add_argument("--log", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--bed", type=Path, help="music bed (the game's own tracks)")
    ap.add_argument("--bed-db", type=float, default=-15.0)
    ap.add_argument("--format", choices=sorted(FORMATS), default="strip")
    ap.add_argument("--accent", default="ruins", help="biome name or r,g,b")
    ap.add_argument("--pick", type=int, default=0, help="rotates through the hooks true to this log")
    ap.add_argument("--design", default="{}", help="JSON recorded in meta.json (the day's plan)")
    a = ap.parse_args()
    L = LAYOUTS[FORMATS[a.format]]
    accent = ACCENTS.get(a.accent) or tuple(int(v) for v in a.accent.split(","))
    design = json.loads(a.design)

    shots, marks = parse_log(a.log, gen=design.get("mode") == "gen")
    if not shots or not any(s["hit"] for s in shots):
        print("GATE: the log has no landed shot; no clip today", file=sys.stderr)
        return 3
    start_f = max(0, marks.get("step1_shot", marks.get("aim", [0]))[0])
    end_f = marks.get("scene_done", marks.get("end"))[-1]
    start, end = start_f / FPS, end_f / FPS
    body = end - start
    total = body + TAIL
    if total > MAX_LEN:
        start = end - (MAX_LEN - TAIL)
        body, total = end - start, MAX_LEN
    hook = make_hook(shots, a.pick)

    a.out.mkdir(parents=True, exist_ok=True)
    work = a.out / "work"
    work.mkdir(exist_ok=True)

    # Timeline (edit seconds): hook 0..2.4, then one caption per shot from its aim to the next
    # shot, call to action for the last CTA_HOLD seconds.
    aims = [f / FPS - start for f in marks.get("aim", [])]
    cta_t = total - CTA_HOLD
    # Voice first: the disclosure line on screen and in every caption depends on whether it exists.
    # Spoken text comes only from the hook and a fixed outro, and passes the same lint.
    spoken = [spoken_intro(hook), OUTRO]
    if any(lint(t) for t in spoken):
        print(f"GATE lint (voice): {[lint(t) for t in spoken]}", file=sys.stderr)
        return 4
    voice = make_voice(hook, work, {"intro": (0.25, cta_t - 0.2), "outro": (cta_t + 0.15, total - 0.1)},
                       log=lambda m: print(m, file=sys.stderr))
    ai_line = AI_LINE_VOICE if voice else AI_LINE
    segs: list[tuple[float, float, Path]] = []
    look = {"ai_line": ai_line, "layout": L, "accent": accent}

    def chip_row(upto: int, phase: str) -> list[tuple[str, str]] | None:
        """Tally chips: shots before `upto` resolved, shot `upto` aiming or resolved, the rest pending."""
        if a.format != "tally":
            return None
        row = []
        for j, s in enumerate(shots):
            res = "kill" if s["kill"] else "hit" if s["hit"] else "miss"
            st = res if j < upto or (j == upto and phase == "r") else "aim" if j == upto else "pending"
            row.append((chip_label(s, st), st))
        return row

    p = work / "ov_hook.png"
    overlay_png(p, hook, None, False, chips=chip_row(-1, "a"), **look)
    first_aim = max(0.0, aims[0]) if aims else 0.0
    segs.append((0.0, first_aim, p))
    caps = []
    # Each shot gets two captions: the odds while aiming, the result only once the game shows
    # it (fire + 0.5 s), so the caption never spoils a roll before it happens.
    for i, s in enumerate(shots):
        t0 = max(0.0, aims[i]) if i < len(aims) else 0.0
        t_res = (s["fire_frame"] / FPS - start + 0.5) if s["fire_frame"] else t0 + 1.0
        t1 = min(aims[i + 1] if i + 1 < len(aims) else cta_t, cta_t)
        if t1 - t0 < 0.4:
            continue
        aim_cap = f"{s['unit']} at {s['target']}: {s['pct']}%"
        cap = shot_caption(s)
        if a.format == "bigodds":
            pair = (("a", f"{s['unit']} at {s['target']}", (f"{s['pct']}%", INK)),
                    ("r", f"{s['unit']} at {s['target']}, {s['pct']}%"
                     + (": missed" if s["broke"] and not s["hit"] else ""),
                     (stamp(s), ORANGE if s["kill"] or s["broke"] else accent if s["hit"] else MUTED)))
        else:
            pair = (("a", aim_cap, None), ("r", cap, None))
        caps += [c for _, c, _ in pair] + [b[0] for _, _, b in pair if b]
        for (tag, c, big), a0, a1 in ((pair[0], t0, min(t_res, t1)), (pair[1], t_res, t1)):
            if a1 - a0 < 0.2:
                continue
            p = work / f"ov_shot{i}{tag}.png"
            overlay_png(p, hook, c, False, big=big, chips=chip_row(i, tag), **look)
            segs.append((a0, a1, p))
    if a.format == "tally":
        caps += [chip_label(s, "kill" if s["kill"] else "hit" if s["hit"] else "miss") for s in shots]
    p = work / "ov_cta.png"
    overlay_png(p, hook, None, True, **look)
    segs.append((cta_t, total + 1, p))

    # Gate: every word on screen and in the post captions passes the wording lint.
    post = {
        "tiktok": f"{hook[0]} {hook[1]}. Real gameplay, the game's own dice. RubbleFront is a turn-based "
                  f"tactics roguelite. Free demo, link in bio. {SEASON}. "
                  f"#RubbleFront #indiegame #tactics #roguelite #gamedev",
        # The odds go in the title: the hook pool is small, and yt_guard returns (does not upload) a video whose
        # title matches one from the last 24 h, so a repeated opener cost the 2026-12-08 and 12-17 YouTube posts.
        "yt_title": f"{hook[0]} {hook[1]} | RubbleFront turn-based tactics",
        "yt_description": f"Real gameplay; every hit chance and result is the game's own roll.\n"
                          f"Free demo for Mac and Windows: https://rubblefront.com\n{SEASON}.\n{ai_line}",
        "instagram": f"{hook[0]} {hook[1]}. Real gameplay, the game's own dice. Free demo for Mac and Windows, "
                     f"link in bio. {SEASON}. {ai_line} #RubbleFront #indiegame #tactics #roguelite",
        "facebook": f"{hook[0]} {hook[1]}. Real gameplay, the game's own dice.\n"
                    f"Free demo for Mac and Windows: https://rubblefront.com\n{SEASON}. {ai_line} #RubbleFront",
    }
    texts = [*hook, *caps, CTA, SEASON, *post.values()]
    problems = [f"{t!r}: {e}" for t in texts for e in lint(t)]
    if problems:
        print("GATE lint:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 4

    iw, ih = (int(v) for v in subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0:s=x", str(a.clip)], capture_output=True, text=True, check=True).stdout.strip().split("x"))
    x, y, cw, ch = fit_crop(L["crop"], iw, ih)
    if (x, y, cw, ch) != tuple(L["crop"]):
        print(f"crop {L['crop']} does not fit the {iw}x{ih} capture; using {(x, y, cw, ch)}", file=sys.stderr)
    inputs = ["-ss", f"{start:.3f}", "-t", f"{body:.3f}", "-i", str(a.clip),
              "-ss", f"{start:.3f}", "-t", f"{body:.3f}", "-i", str(a.clip.with_suffix(".wav"))]
    for _, _, png in segs:
        inputs += ["-loop", "1", "-i", str(png)]
    fc = [f"color=c=0x0f1320:s={W}x{H}:r={FPS}:d={total:.3f}[bg]",
          f"[0:v]crop={cw}:{ch}:{x}:{y},scale={W}:{L['game_h']}:flags=lanczos,setsar=1,"
          f"tpad=stop_mode=clone:stop_duration={TAIL}[g]",
          f"[bg][g]overlay=0:{L['top']}[v0]"]
    last = "v0"
    for i, (t0, t1, _) in enumerate(segs):
        fc.append(f"[{last}][{i + 2}:v]overlay=0:0:enable='between(t,{t0:.3f},{t1:.3f})'[v{i + 1}]")
        last = f"v{i + 1}"
    fc.append(f"[{last}]format=yuv420p[vout]")
    # Audio: game sound, the bed (ducked under the voice) and the voice lines at their slots.
    aud = [f"[1:a]apad=pad_dur={TAIL}[ga]"]
    mix = ["[ga]"]
    nxt = len(segs) + 2
    if voice:
        vos = []
        for k, ln in enumerate(voice["lines"]):
            inputs += ["-i", ln["file"]]
            ms = int(ln["start"] * 1000)
            aud.append(f"[{nxt}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms},"
                       f"volume=1.6[vo{k}]")
            vos.append(f"[vo{k}]")
            nxt += 1
        aud.append(f"{''.join(vos)}amix=inputs={len(vos)}:normalize=0,apad,atrim=0:{total:.3f}"
                   + ("[vo];[vo]asplit[vk][vm]" if a.bed else "[vm]"))
    if a.bed:
        inputs += ["-stream_loop", "-1", "-i", str(a.bed)]
        aud.append(f"[{nxt}:a]atrim=0:{total:.3f},volume={a.bed_db}dB,"
                   f"afade=t=out:st={total - 1.2:.3f}:d=1.2[bd]")
        if voice:
            aud.append("[bd][vk]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[bdd]")
            mix.append("[bdd]")
        else:
            mix.append("[bd]")
    if voice:
        mix.append("[vm]")
    aud.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0[am]" if len(mix) > 1 else "[ga]anull[am]")
    fc.append(";".join(aud))
    raw = work / "raw.mp4"
    run(["ffmpeg", "-hide_banner", "-y", *inputs, "-filter_complex", ";".join(fc),
         "-map", "[vout]", "-map", "[am]", "-t", f"{total:.3f}", "-r", str(FPS),
         "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-c:a", "pcm_s16le", str(raw)])
    # Loudness: two-pass loudnorm to -14 LUFS, then a limiter (the v5 trailer chain).
    err = run(["ffmpeg", "-hide_banner", "-i", str(raw), "-af",
               "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
          f"linear=true,alimiter=limit=0.85,aresample=48000")
    out = a.out / "clip.mp4"
    run(["ffmpeg", "-hide_banner", "-y", "-i", str(raw), "-c:v", "copy", "-af", ln,
         "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", str(out)])
    i_lufs, tp = loudness(out)
    # Short clips (under ~8 s) leave loudnorm's linear mode off target; one plain gain pass fixes it.
    if abs(i_lufs + 14.0) > 0.8:
        fixed = a.out / "work" / "clip_gain.mp4"
        run(["ffmpeg", "-hide_banner", "-y", "-i", str(out), "-c:v", "copy", "-af",
             f"volume={-14.0 - i_lufs:.2f}dB,alimiter=limit=0.85", "-c:a", "aac", "-b:a", "320k",
             "-movflags", "+faststart", str(fixed)])
        fixed.replace(out)
        i_lufs, tp = loudness(out)
    # The limiter caps sample peaks; AAC encoding can still push true peak over -0.5 dBTP. Trim the
    # overshoot plus 0.5 dB of margin (costs under 1 LU, which the -15.5 floor absorbs).
    # Gravelly voices overshoot more after re-encoding, so up to three passes with a growing margin
    # (-1.0, -1.5, -2.0 dBTP targets); the -15.5 LUFS floor still gates the result.
    for margin in (1.0, 1.5, 2.0):
        if tp <= -0.5:
            break
        trimmed = a.out / "work" / "clip_trim.mp4"
        run(["ffmpeg", "-hide_banner", "-y", "-i", str(out), "-c:v", "copy", "-af",
             f"volume={-margin - tp:.2f}dB", "-c:a", "aac", "-b:a", "320k",
             "-movflags", "+faststart", str(trimmed)])
        trimmed.replace(out)
        i_lufs, tp = loudness(out)
    # Rescue: the peak trims above lower the whole mix, which can sink it under the -15.5 floor
    # (2026-11-28 and a 2026-12-05 dry run hit -16.1). Gain back to -14 under a limiter at -3 dBFS with
    # auto level off (alimiter's default auto level renormalizes to 0 dBFS and undoes the ceiling).
    if not (-15.5 <= i_lufs <= -12.5 and tp <= -0.5):
        rescued = a.out / "work" / "clip_rescue.mp4"
        run(["ffmpeg", "-hide_banner", "-y", "-i", str(out), "-c:v", "copy", "-af",
             f"volume={-14.0 - i_lufs:.2f}dB,alimiter=limit=0.71:level=disabled", "-c:a", "aac",
             "-b:a", "320k", "-movflags", "+faststart", str(rescued)])
        r_lufs, r_tp = loudness(rescued)
        if -15.5 <= r_lufs <= -12.5 and r_tp <= -0.5:
            rescued.replace(out)
            i_lufs, tp = r_lufs, r_tp
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout)
    gates = {"lufs": i_lufs, "true_peak": tp, "duration": dur,
             "lufs_ok": -15.5 <= i_lufs <= -12.5, "peak_ok": tp <= -0.5, "len_ok": dur < 15.0}
    # Phone check: 480 px wide grabs at the hook, each shot caption and the call to action.
    grabs = [1.0] + [min(t1 - 0.1, t0 + 1.2) for t0, t1, _ in segs[1:-1]] + [total - 1.0]
    tiles = []
    for k, t in enumerate(grabs):
        f = work / f"qa{k}.png"
        run(["ffmpeg", "-hide_banner", "-y", "-ss", f"{t:.2f}", "-i", str(out), "-frames:v", "1",
             "-vf", "scale=480:-1", str(f)])
        tiles.append(Image.open(f))
    sheet = Image.new("RGB", (480 * len(tiles), tiles[0].height))
    for k, t in enumerate(tiles):
        sheet.paste(t, (480 * k, 0))
    sheet.save(a.out / "qa.png")
    meta = {"hook": hook, "captions": caps, "shots": shots, "start": start, "segments":
            [(round(t0, 2), round(t1, 2)) for t0, t1, _ in segs], "post": post, "gates": gates,
            "synthetic_media": True, "source": {"clip": str(a.clip), "log": str(a.log)},
            "bed": str(a.bed) if a.bed else None, "voice": voice, "ai_line": ai_line,
            "format": a.format, "accent": list(accent), "pick": a.pick, "design": design}
    (a.out / "meta.json").write_text(json.dumps(meta, indent=2))
    ok = gates["lufs_ok"] and gates["peak_ok"] and gates["len_ok"]
    print(json.dumps({"out": str(out), **gates, "hook": hook, "captions": caps}, indent=2))
    return 0 if ok else 5


if __name__ == "__main__":
    sys.exit(main())
