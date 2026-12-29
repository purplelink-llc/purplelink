#!/usr/bin/env python3
"""RubbleFront dev log: the same battle filmed in the build before a fix and the build with it.

The capture is seeded, so both builds play the same turn with the same dice; the shot logs must match or
nothing is made. The footage is real: "before" is the old commit, rebuilt and filmed, never a mock-up.
Finished episodes go on a shelf and are looked at before they can post (post needs a READY file, see shelf.py).

    python3 make_devlog.py EPISODE [--recapture]

Writes ~/.purplelink/rubblefront-daily/devlog/EPISODE/{clip.mp4,meta.json,qa.png}.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_clip import (ACCENTS, BG, FPS, H, INK, MUTED, ORANGE, SEASON, W, centered,  # noqa: E402
                       fit, font, loudness, overlay_png, run)
from rf_lint import lint  # noqa: E402
from rf_steam import STEAM_SEARCH, steam_link  # noqa: E402
from rf_voice import MODEL, OUTRO, api_key, duration, synth, voice_pin  # noqa: E402

STATE = Path(os.environ.get("RF_DAILY_STATE", Path.home() / ".purplelink" / "rubblefront-daily"))
SHELF = STATE / "devlog"
RF = Path("/Volumes/Extreme SSD/RubbleFront")
TREES = Path("/Volumes/Extreme SSD/_worktrees/RubbleFront")
GODOT = "/Applications/Godot.app/Contents/MacOS/Godot"
TOP, GAME_H = 260, 1240
GAP, CTA_LEN, MAX_LEN = 0.35, 3.0, 40.0


def capture(ep: dict, side: str, out: Path) -> None:
    """Film the episode's scene in the build before (parent commit) or after the fix."""
    tree = TREES / f"devlog-{side}"
    rev = ep["after"] + ("~1" if side == "before" else "")
    if not tree.exists():
        run(["git", "-C", str(RF), "worktree", "add", "-q", "--detach", str(tree), rev])
    # Godot's import rewrites and adds files in these capture-only worktrees; drop them or the checkout refuses.
    run(["git", "-C", str(tree), "checkout", "-q", "--", "."])
    run(["git", "-C", str(tree), "clean", "-fdq", "--", "game"])
    run(["git", "-C", str(tree), "checkout", "-q", "--detach", rev])
    for _ in range(2):      # the import sometimes dies with a bus error on exit; a second pass is quick
        if subprocess.run([GODOT, "--headless", "--path", str(tree / "game"), "--import"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240).returncode == 0:
            break
    avi = out / f"{side}.avi"
    with (out / f"{side}.log").open("w") as log:
        subprocess.run([GODOT, "--path", str(tree / "game"), "--write-movie", str(avi), "--fixed-fps", str(FPS),
                        "--resolution", "1024x1790", "res://tools/trailer_runner.tscn", "--", "--clip=v", "--hud4",
                        "--ui=1.4", "--win=1024x1790", "--botpad=480", "--odds", f"--scene={ep['scene']}",
                        f"--seed={ep['seed']}"], stdout=log, stderr=subprocess.STDOUT, timeout=150,
                       env={**os.environ, "RUBBLEFRONT_TEST_ID": "devlog"})
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(avi), "-c:v", "libx264", "-crf", "12", "-preset",
         "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", str(out / f"{side}.mp4")])
    avi.unlink()
    rev_now = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    (out / f"{side}.rev").write_text(rev_now.stdout.strip())


def dice(log: Path) -> list[str]:
    return [ln for ln in log.read_text(errors="replace").splitlines() if ln.startswith("LOG ")]


def frames(path: Path) -> np.ndarray:
    wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                         "-of", "csv=p=0:s=x", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    w, h = map(int, wh.split("x"))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def box(zoom: list[float], w: int, h: int) -> tuple[float, float, float, float]:
    """Crop with the game box's shape around a centre, kept inside the capture."""
    cw = min(zoom[2], w, h * W / GAME_H)
    ch = cw * GAME_H / W
    x = min(max(zoom[0] - cw / 2, 0), w - cw)
    y = min(max(zoom[1] - ch / 2, 0), h - ch)
    return x, y, x + cw, y + ch


def chunks(text: str, room: int = 76) -> list[str]:
    """Subtitle pages: whole sentences when they fit two lines, else balanced parts that break at a comma if one is near."""
    pages: list[str] = []
    for sent in re.split(r"(?<=[.?!]) ", text):
        if pages and len(pages[-1]) + len(sent) < room:
            pages[-1] += " " + sent
            continue
        while len(sent) > room:
            goal = len(sent) / -(-len(sent) // room)
            cut = min((m.end() for m in re.finditer(r"\S+ ", sent) if m.end() <= room),
                      key=lambda e: abs(e - goal) - (12 if sent[e - 2] == "," else 0))
            pages.append(sent[:cut].strip())
            sent = sent[cut:]
        pages.append(sent)
    out = []
    for pg in pages:
        if len(pg) > 40:                    # two lines of about the same length, never a lone last word
            cut = min((m.start() for m in re.finditer(" ", pg)), key=lambda e: abs(e - len(pg) / 2))
            pg = pg[:cut] + "\n" + pg[cut + 1:]
        out.append(pg)
    return out


def label(img: Image.Image, text: str, x: int, fill, right: bool = False, y: int = 150) -> None:
    d = ImageDraw.Draw(img)
    f = font("PlusJakartaSans-Bold.ttf", 40)
    w = d.textlength(text, font=f) + 48
    x0 = x - w if right else x
    d.rounded_rectangle((x0, TOP + y, x0 + w, TOP + y + 68), radius=16, fill=fill)
    d.text((x0 + 24, TOP + y + 8), text, font=f, fill=BG)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("episode")
    ap.add_argument("--recapture", action="store_true")
    a = ap.parse_args()
    ep = next((e for e in json.loads((HERE / "devlogs.json").read_text())["episodes"] if e["id"] == a.episode), None)
    if ep is None:
        sys.exit(f"no episode {a.episode!r} in devlogs.json")
    out = SHELF / ep["id"]
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    (out / "READY").unlink(missing_ok=True)      # a new cut has to be looked at again

    says = [b["say"] for b in ep["beats"]]
    body = (f"{ep['hook']} {ep['summary']} Real footage: the same battle and the same dice in the old build and "
            f"the new one.")
    tags = "#RubbleFront #indiegame #devlog #gamedev #tactics"
    post = {"tiktok": f"{body} Free demo, link in bio. {SEASON}. {tags}",
            "yt_title": f"{ep['hook']} | RubbleFront dev log",
            "yt_description": f"{body}\nFree demo for Mac and Windows: https://rubblefront.com\n{STEAM_SEARCH}.\n{tags}",
            "instagram": f"{body} Free demo for Mac and Windows, link in bio. {SEASON}. {tags}",
            "facebook": f"{body}\nFree demo for Mac and Windows: https://rubblefront.com\n{SEASON}: {steam_link(out)}\n#RubbleFront"}
    bad = [f"{t!r}: {e}" for t in [*says, ep["hook"], ep["sub"], *post.values()] for e in lint(t)]
    if bad:
        print("GATE lint:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 4

    for side in ("before", "after"):
        if a.recapture or not (work / f"{side}.mp4").exists():
            capture(ep, side, work)
    if not dice(work / "before.log") or dice(work / "before.log") != dice(work / "after.log"):
        print("GATE: the two builds did not play the same turn", file=sys.stderr)
        return 3
    shot = {s: (work / f"{s}.rev").read_text() for s in ("before", "after") if (work / f"{s}.rev").exists()}
    if len(shot) != 2 or shot["before"] == shot["after"]:
        print("GATE: no proof of which build was filmed; use --recapture", file=sys.stderr)
        return 3
    vids = {s: frames(work / f"{s}.mp4") for s in ("before", "after")}

    key, vid = api_key(), voice_pin()
    if not key or not vid:
        print("GATE: no RubbleFront voice", file=sys.stderr)
        return 5
    lines, t = [], 0.2
    for i, text in enumerate([*says, OUTRO]):
        mp3, txt = work / f"vo_{i}.mp3", work / f"vo_{i}.txt"
        if not mp3.exists() or not txt.exists() or txt.read_text() != text:   # reuse paid audio on a re-cut
            synth(text, mp3, vid, key)
            txt.write_text(text)
        lines.append({"text": text, "file": str(mp3), "start": round(t, 3), "dur": round(duration(mp3), 3)})
        t += lines[-1]["dur"] + GAP
    cta_t = lines[-1]["start"] - 0.15
    total = max(t, cta_t + CTA_LEN)
    starts = [0.0] + [ln["start"] - 0.1 for ln in lines[1:-1]] + [cta_t]

    accent = ACCENTS[ep["accent"]]
    base = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(base)
    centered(d, 92, ep["hook"], fit(d, ep["hook"], "Fraunces-SemiBold.ttf", 66), INK)
    centered(d, 184, ep["sub"], font("PlusJakartaSans-Bold.ttf", 42), accent)
    cta = work / "cta.png"
    overlay_png(cta, None, None, True)
    cta_img = Image.open(cta)

    def game(side: str, n: int, zoom: list[float]) -> Image.Image:
        v = vids[side]
        fr = v[min(max(n, 0), len(v) - 1)]
        return Image.fromarray(fr).resize((W, GAME_H), Image.LANCZOS, box=box(zoom, fr.shape[1], fr.shape[0]))

    raw = work / "video.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                            "-pix_fmt", "yuv420p", str(raw)], stdin=subprocess.PIPE)
    shown = []
    for k in range(int(total * FPS)):
        now = k / FPS
        i = max(j for j, s in enumerate(starts) if s <= now)
        beat = ep["beats"][min(i, len(ep["beats"]) - 1)]
        t0 = starts[min(i, len(ep["beats"]) - 1)]
        n = beat.get("at", 0) + round((now - t0) * FPS)
        zoom = beat["zoom"]
        if "hold" in beat or "picture" in beat:
            # One frame of both builds, frozen with a slow push in: for a moment too short to see at any speed.
            n = beat.get("hold", 0)
            zoom = [zoom[0], zoom[1], zoom[2] * (1 - 0.018 * (now - t0))]
        elif "still" in beat:
            # A quiet stretch with no menu open, played back and forth so the units keep breathing, with a slow push in.
            lo, hi = beat["still"]
            m = round((now - t0) * FPS) % (2 * (hi - lo))
            n = lo + min(m, 2 * (hi - lo) - m)
            zoom = [zoom[0], zoom[1], zoom[2] * (1 - 0.018 * (now - t0))]
        elif "replay" in beat:
            lo, hi = beat["replay"]
            n = lo + round((now - t0) * FPS / 2) % (hi - lo)      # half speed: the moment is about a second long
        img = base.copy()
        side = "after" if beat["view"] == "after" else "before"
        tag_y = beat.get("tag_y", 150)      # lower the BEFORE/AFTER tag when it would cover the thing being shown
        if "picture" in beat:      # a still from somewhere else, e.g. the trailer, with its own tag
            pic = Image.open(HERE / beat["picture"]).convert("RGB")
            img.paste(pic.resize((W, GAME_H), Image.LANCZOS, box=box(zoom, *pic.size)), (0, TOP))
        else:
            img.paste(game(side, n, zoom), (0, TOP))
        if beat["view"] == "wipe":
            # hold the old picture briefly, then sweep the new one in from the left
            u = min(1.0, max(0.0, (now - t0 - 0.5) / max(0.5, starts[i + 1] - t0 - 1.1)))
            x = int(W * u * u * (3 - 2 * u))
            if x:
                img.paste(game("after", n, zoom).crop((0, 0, x, GAME_H)), (0, TOP))
                ImageDraw.Draw(img).rectangle((x - 4, TOP, x + 4, TOP + GAME_H), fill=INK)
            if x > 230:
                label(img, "AFTER", 32, accent, y=tag_y)
            if x < W - 270:
                label(img, "BEFORE", W - 32, MUTED, right=True, y=tag_y)
        else:
            label(img, beat.get("tag", side.upper()), 32, accent if side == "after" else MUTED, y=tag_y)
        if i >= len(ep["beats"]):
            img.paste(cta_img, (0, 0), cta_img)
        else:
            pages = chunks(beat["say"])
            ln = lines[i]
            frac = min(0.999, max(0.0, (now - ln["start"]) / ln["dur"]))
            sizes = np.cumsum([len(p) for p in pages]) / sum(len(p) for p in pages)
            page = pages[int(np.searchsorted(sizes, frac, side="right"))]
            dd = ImageDraw.Draw(img)
            for r, row in enumerate(page.split("\n")):
                centered(dd, TOP + GAME_H + 34 + r * 58, row, font("PlusJakartaSans-Bold.ttf", 44), INK)
            if page not in shown:
                shown.append(page)
        enc.stdin.write(img.tobytes())
    enc.stdin.close()
    if enc.wait():
        return 6

    # Sound: the pinned voice over the game's own battle track, ducked, then loudness to -14 LUFS.
    bed = RF / "game/audio/music" / ("battle_desert_mid_drive.ogg" if ep["accent"] == "desert" else "battle_mid_drive.ogg")
    inputs = ["-stream_loop", "-1", "-i", str(bed)]
    fc = [f"[0:a]atrim=0:{total:.3f},volume=-15dB,afade=t=out:st={total - 1.2:.3f}:d=1.2[bd]"]
    for j, ln in enumerate(lines):
        inputs += ["-i", ln["file"]]
        ms = int(ln["start"] * 1000)
        fc.append(f"[{j + 1}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=1.6[v{j}]")
    fc.append("".join(f"[v{j}]" for j in range(len(lines))) +
              f"amix=inputs={len(lines)}:normalize=0,apad,atrim=0:{total:.3f},asplit[vk][vm]")
    fc.append("[bd][vk]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[b2]")
    fc.append("[b2][vm]amix=inputs=2:normalize=0[a]")
    wav = work / "mix.wav"
    run(["ffmpeg", "-hide_banner", "-y", *inputs, "-filter_complex", ";".join(fc), "-map", "[a]", str(wav)])
    clip = out / "clip.mp4"
    gain = -14.0 - loudness(wav)[0]
    for _ in range(4):
        run(["ffmpeg", "-hide_banner", "-y", "-i", str(raw), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v",
             "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.71:level=disabled,aresample=48000", "-c:a", "aac",
             "-b:a", "320k", "-shortest", "-movflags", "+faststart", str(clip)])
        lufs, tp = loudness(clip)
        if abs(lufs + 14) <= 0.6:
            break
        gain += -14 - lufs
    dur = duration(clip)
    gates = {"lufs": lufs, "true_peak": tp, "duration": dur, "lufs_ok": -15.5 <= lufs <= -12.5, "peak_ok": tp <= -0.5,
             "len_ok": 10 <= dur <= MAX_LEN}
    meta = {"kind": "devlog", "episode": ep["id"], "pr": ep["pr"], "after": ep["after"], "filmed": shot, "hook": [ep["hook"], ep["sub"]],
            "captions": shown, "post": post, "gates": gates, "synthetic_media": True, "dice": dice(work / "before.log"),
            "voice": {"engine": "elevenlabs", "voice_id": vid, "model": MODEL, "lines": lines},
            "format": "devlog", "accent": list(accent), "bed": str(bed)}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-vf",
         f"fps=10/{dur:.3f},scale=360:-1,tile=5x2", "-frames:v", "1", str(out / "qa.png")])
    print(json.dumps({"out": str(clip), **gates}))
    return 0 if all(gates[k] for k in ("lufs_ok", "peak_ok", "len_ok")) else 7


if __name__ == "__main__":
    sys.exit(main())
