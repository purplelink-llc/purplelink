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
TOP = 260            # hook strip height
GAME_H = 1240        # game box height (1080 wide)
CROP = (110, 200, 860, 987)  # x, y, w, h in the 1024x1730 capture (about 1.26x punch-in)
TAIL = 1.2           # seconds the last frame is held under the call to action
CTA_HOLD = 3.0
MAX_LEN = 14.8
BG = (15, 19, 32)
INK = (245, 242, 255)
MUTED = (185, 178, 214)
CYAN = (43, 208, 222)
ORANGE = (255, 106, 31)
AI_LINE = "The art is AI-generated; the game, rules and code are mine."
AI_LINE_VOICE = "Art and voice are AI-generated; the game, rules and code are mine."
CTA = "Free demo: link in bio"
SEASON = "Full game Spring 2027"

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rf_lint import lint  # noqa: E402
from rf_voice import OUTRO, make_voice, spoken_intro  # noqa: E402

SHOT_RE = re.compile(
    r"^LOG Your (?P<unit>[\w ]+?) fires at the enemy (?P<target>[\w ]+?) \((?P<pct>\d+)%\): "
    r"(?P<result>.+?)\.$")
MARK_RE = re.compile(r"^MARK (?P<name>\S+) frame (?P<frame>\d+)")


def parse_log(path: Path) -> tuple[list[dict], dict[str, list[int]]]:
    shots, marks = [], {}
    fire_frames: list[int] = []
    for line in path.read_text(errors="replace").splitlines():
        m = MARK_RE.match(line)
        if m:
            marks.setdefault(m["name"], []).append(int(m["frame"]))
            if m["name"] == "fire":
                fire_frames.append(int(m["frame"]))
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
                "fire_frame": fire_frames[-1] if fire_frames else None,
            })
    return shots, marks


def words(n: int) -> str:
    return ["No", "One", "Two", "Three", "Four", "Five", "Six"][n] if n < 7 else str(n)


def make_hook(shots: list[dict]) -> tuple[str, str]:
    """Two short lines, both true to the log."""
    kills = sum(s["kill"] for s in shots)
    misses = sum(not s["hit"] for s in shots)
    pcts = " ".join(f"{s['pct']}%" for s in shots)
    low = min(shots, key=lambda s: s["pct"])
    if kills and kills == len(shots):
        if len(shots) == 1:
            return "One shot. One kill.", pcts
        return f"{words(len(shots))} shots. {words(kills)} kills.", pcts
    if low["hit"] and low["pct"] <= 45:
        return f"A {low['pct']}% shot.", "Watch it land."
    if misses and any(s["pct"] >= 80 and not s["hit"] for s in shots):
        hi = max((s for s in shots if not s["hit"]), key=lambda s: s["pct"])
        return f"{hi['pct']}% and it missed.", "The dice are the game's own."
    if len(shots) == 1:
        return "One shot. Real odds.", pcts
    return f"{words(len(shots))} shots. Real odds.", pcts


def shot_caption(s: dict) -> str:
    if not s["hit"]:
        out = "miss"
    elif s["kill"]:
        out = "critical, destroyed" if s["crit"] else "destroyed"
    else:
        out = "critical hit" if s["crit"] else "hit"
    return f"{s['unit']} at {s['target']}, {s['pct']}%: {out}"


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    base = Path("/Volumes/Extreme SSD/RubbleFront/game/ui/fonts")
    return ImageFont.truetype(str(base / name), size)


def centered(d: ImageDraw.ImageDraw, y: int, text: str, f, fill) -> None:
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


def overlay_png(path: Path, hook: tuple[str, str] | None, caption: str | None, cta: bool,
                ai_line: str = AI_LINE) -> None:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if hook:
        centered(d, 92, hook[0], font("Fraunces-SemiBold.ttf", 76), INK)
        centered(d, 186, hook[1], font("PlusJakartaSans-Bold.ttf", 44), CYAN)
    y0 = TOP + GAME_H
    if caption:
        centered(d, y0 + 40, caption, font("PlusJakartaSans-Bold.ttf", 42), INK)
    if cta:
        centered(d, y0 + 24, "RubbleFront", font("Fraunces-SemiBold.ttf", 64), INK)
        centered(d, y0 + 108, CTA, font("PlusJakartaSans-Bold.ttf", 44), ORANGE)
        centered(d, y0 + 168, SEASON, font("PlusJakartaSans-Regular.ttf", 34), MUTED)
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
    a = ap.parse_args()

    shots, marks = parse_log(a.log)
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
    hook = make_hook(shots)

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
    p = work / "ov_hook.png"
    overlay_png(p, hook, None, False, ai_line)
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
        caps += [aim_cap, cap]
        for tag, c, a0, a1 in (("a", aim_cap, t0, min(t_res, t1)), ("r", cap, t_res, t1)):
            if a1 - a0 < 0.2:
                continue
            p = work / f"ov_shot{i}{tag}.png"
            overlay_png(p, hook, c, False, ai_line)
            segs.append((a0, a1, p))
    p = work / "ov_cta.png"
    overlay_png(p, hook, None, True, ai_line)
    segs.append((cta_t, total + 1, p))

    # Gate: every word on screen and in the post captions passes the wording lint.
    post = {
        "tiktok": f"{hook[0]} {hook[1]}. Real gameplay, the game's own dice. RubbleFront is a turn-based "
                  f"tactics roguelite. Free demo, link in bio. {SEASON}. "
                  f"#RubbleFront #indiegame #tactics #roguelite #gamedev",
        "yt_title": f"{hook[0]} | RubbleFront turn-based tactics",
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

    x, y, cw, ch = CROP
    inputs = ["-ss", f"{start:.3f}", "-t", f"{body:.3f}", "-i", str(a.clip),
              "-ss", f"{start:.3f}", "-t", f"{body:.3f}", "-i", str(a.clip.with_suffix(".wav"))]
    for _, _, png in segs:
        inputs += ["-loop", "1", "-i", str(png)]
    fc = [f"color=c=0x0f1320:s={W}x{H}:r={FPS}:d={total:.3f}[bg]",
          f"[0:v]crop={cw}:{ch}:{x}:{y},scale={W}:{GAME_H}:flags=lanczos,setsar=1,"
          f"tpad=stop_mode=clone:stop_duration={TAIL}[g]",
          f"[bg][g]overlay=0:{TOP}[v0]"]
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
            "bed": str(a.bed) if a.bed else None, "voice": voice, "ai_line": ai_line}
    (a.out / "meta.json").write_text(json.dumps(meta, indent=2))
    ok = gates["lufs_ok"] and gates["peak_ok"] and gates["len_ok"]
    print(json.dumps({"out": str(out), **gates, "hook": hook, "captions": caps}, indent=2))
    return 0 if ok else 5


if __name__ == "__main__":
    sys.exit(main())
