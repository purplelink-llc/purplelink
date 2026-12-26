"""A vertical, looping Short of the rainy-forest scene, from the layers of blender/rain_short.py and the theme's own recorded sound.

    python3.12 rainshort.py --layers DIR --stills OUT [--frames 0,48]        a few frames as PNGs, for looking at
    python3.12 rainshort.py --layers DIR --out FILE.mp4                      the whole 30 s Short (needs HEARTHSIDE_RECORDINGS)

The picture is drawn on a 216x384 art grid and enlarged exactly 5x to 1080x1920. It loops the way beachshort.py's does: the flame is made to
repeat in 30 s, what does not (the rain, the sparks) is faded in from the frames that follow the last one, and the sound is joined the way
longform.py's loops are. The musician tips back the hat at once, feeds the fire half way through, and the fox wakes near the end.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

import bgloop
import longform as lg
import rainpack
import rainpose
import snowfx as fx
import themes

V = rainpose.VERT
W, H, SCALE = V["cols"], V["rows"], V["scale"]
SECONDS = 30.0
XF = 0.6                                # seconds over which the effects rejoin their start
SEED = 7                                # the long video's seed: its sound and its music
LOOK_AT, FEED_AT, WAKE_AT = 12, 195, 240     # frames

# the effects, pointed at the tall grid; this is its own process, so nothing else sees it
fx.W, fx.H = W, H
_flame = fx.flame


def flame(n: int, *where) -> tuple:
    """A flame that repeats with the clip, so it is never faded (two shapes over each other show as a ghost) and never jumps."""
    return _flame(n, *where, half=True)


fx.flame = flame
rainpose.vertical()
rainpose.FOX_BREATH = 90                    # 450 frames of Short: five breaths, so the fox does not jump when it replays


def comp() -> dict:
    """rainpack.COMP in the tall window's own pixels."""
    def at(points):
        return [(c - V["left"], r - V["top"]) for c, r in points]

    col = V["fire"][0]
    height, hw = V["flame"]
    return dict(fire=(col - V["left"], rainpack.COMP["fire"][1] - V["top"], height, hw), opening=at(V["opening"]), lip=at(V["lip"]),
                shape=(H, W), top=V["top"])


def state(n: int) -> tuple:
    """(musician's pose or None, fox's pose or None, frames since the stick landed or -1) at frame n of the Short."""
    who = fox = None
    sparks = -1
    for kind, start in (("look", LOOK_AT), ("feed", FEED_AT), ("wake", WAKE_AT)):
        group, length, _ = rainpose.ACTIONS[kind]
        k = n - start
        if 0 <= k < length:
            if group == "who":
                who = rainpose.pose(kind, k)
            else:
                fox = rainpose.pose(kind, k)
    if n >= FEED_AT + rainpose.SPARKS_AT:
        sparks = n - (FEED_AT + rainpose.SPARKS_AT)
    return who, fox, sparks


def picture(lay, n: int, frames: int) -> np.ndarray:
    who, fox, sparks = state(n)
    img = lay.frame(n, who, fox, sparks)
    xf = int(round(XF * fx.FPS))
    if n < xf:
        w = n / xf
        img = lay.frame(n + frames, who, fox, sparks) * (1 - w) + img * w
    return img


# the long video's palette has no mid dark browns, so the near floor (a quarter of the tall frame) dithered into its olive darks
FLOOR_BROWNS = ((28, 18, 10), (36, 24, 13), (45, 30, 17))


def quantiser():
    pal = np.array(json.loads(rainpack.PALETTE_FILE.read_text()), dtype=np.uint8)      # the long video's colours
    step = bgloop.palette_step(pal) * rainpack.DITHER
    pal = np.vstack([pal, np.array(FLOOR_BROWNS, dtype=np.uint8)])
    lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
    return lambda img: pal[bgloop.quantise(img, pal, lab, step)]


def enlarge(a: np.ndarray) -> Image.Image:
    return Image.fromarray(a.astype(np.uint8)).resize((W * SCALE, H * SCALE), Image.NEAREST)


def video(lay, q, frames: int, out: Path) -> None:
    cmd = [lg.FFMPEG, "-hide_banner", "-loglevel", "warning", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-video_size", f"{W * SCALE}x{H * SCALE}",
           "-framerate", str(fx.FPS), "-i", "pipe:0", "-vf", "fps=30,format=yuv420p", *lg.X264, str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for n in range(frames):
        p.stdin.write(enlarge(q(picture(lay, n, frames))).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg video encode failed")


def sound(work: Path) -> None:
    cls = themes.get("rain")
    total = SECONDS + lg.LOOP_XF
    tracks = lg.plan_tracks(cls, total, SEED, lg.music_cfg(cls, "chiptune"))
    theme = cls(SEED, total, bpm_at=lg.bpm_lookup(tracks), options={"bg": "code"})
    theme.events = [(round((FEED_AT + rainpose.SPARKS_AT) / fx.FPS, 2), "settle", 3.0)]     # the log settling, as in the long video
    lg.audio_stage(theme, tracks, total, work, True, 2, False, loop_tail=lg.LOOP_XF, sound="chiptune", bed_on=True, seed=SEED)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True)
    ap.add_argument("--stills", default="")
    ap.add_argument("--frames", default="0")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    lay = rainpack.Layers(Path(a.layers), comp())
    frames = int(round(SECONDS * fx.FPS))
    q = quantiser()
    if a.stills:
        out = Path(a.stills)
        out.mkdir(parents=True, exist_ok=True)
        for n in (int(x) for x in a.frames.split(",")):
            enlarge(q(picture(lay, n, frames))).save(out / f"f{n:04d}.png")
        return
    out = Path(a.out).resolve()
    work = out.parent / (out.name + ".work")
    work.mkdir(parents=True, exist_ok=True)
    sound(work)
    video(lay, q, frames, work / "video.mp4")
    lg.mux_stage(work, SECONDS, out)
    enlarge(q(picture(lay, LOOK_AT + 36, frames))).save(out.with_name(out.stem + "-thumb.jpg"), quality=92)
    print(json.dumps(json.loads((work / "audio.json").read_text()), indent=1))
    lg.clean_work(work)


if __name__ == "__main__":
    main()
