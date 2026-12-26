"""A vertical, looping Short of the beach-keeper scene, from the layers of blender/beach_short.py and the theme's own recorded sound.

    python3.12 beachshort.py --layers DIR --stills OUT [--frames 0,30]        a few frames as PNGs, for looking at
    python3.12 beachshort.py --layers DIR --out FILE.mp4                      the whole 30 s Short (needs HEARTHSIDE_RECORDINGS)

The picture is drawn on a 180x320 art grid and enlarged exactly 6x to 1080x1920. The effects of beachfx.py and snowfx.py are the same ones,
pointed at that grid. It loops: the clip is half of the effects' 60 s cycle, so the waves, the lighthouse and the breathing come round
exactly, and the flame is made to repeat in 30 s. The water, sparks and smoke of the first moments are faded in from the frames that follow the last one. The sound loops the way
longform.py's loops do. The keeper lays a stick on the fire at once and the cat flicks its ear and tail half way through.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

import beachfx as bx
import beachpack
import bgloop
import longform as lg
import scenepack
import snowfx as fx
import themes

W, H, SCALE = 180, 320, 6
LEFT, TOP = 88, -60                     # the window of the wide art grid (blender/beach_short.py)
SECONDS = 30.0
XF = 0.6                                # seconds over which the effects rejoin their start; short, so no double flame shows
FEED_AT, FLICK_AT = 4, 240              # frames

# the wide picture's effects, pointed at the tall grid; this is its own process, so nothing else sees it
bx.W = fx.W = W
bx.H = fx.H = H
bx.HORIZON = 70 - TOP
bx.FIRE_X, bx.FIRE_BASE = bx.FIRE_X - LEFT, bx.FIRE_BASE - TOP
bx.LAMP = (40.0, 19.0 - TOP)


def sky() -> np.ndarray:
    """beachfx.sky() for a tall frame: more night above the same horizon."""
    stops = ((0, (2, 9, 17)), (60, (3, 14, 22)), (84, (6, 30, 38)), (108, (12, 56, 58)), (124, (26, 86, 78)), (130, (52, 118, 100)),
             (131, (12, 52, 58)), (144, (10, 44, 52)), (172, (8, 32, 40)), (320, (8, 30, 36)))
    rows = np.arange(H) + 0.5
    g = np.stack([np.interp(rows, [s[0] for s in stops], [s[1][k] for s in stops]) for k in range(3)], -1)
    img = np.repeat(g[:, None, :], W, axis=1)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    across = ((yy - 46) - (xx - 90) * -0.34) / 15.0
    milk = np.exp(-across ** 2) * fx.noise(xx / 9.0, yy / 6.0, 11) * np.clip((116 - yy) / 26.0, 0, 1)
    img += (np.floor(milk * 6) / 6.0)[..., None] * np.array((18.0, 40.0, 40.0))
    r = np.random.default_rng(52)
    for _ in range(230):
        x, y = int(r.integers(0, W)), int(r.random() ** 1.1 * 120)
        c = np.array((150.0, 196.0, 186.0)) if r.random() < 0.8 else np.array((214.0, 222.0, 190.0))
        a = min(0.18 + 0.45 * r.random() + 0.3 * math.exp(-across[y, x] ** 2), 0.8)
        img[y, x] = img[y, x] * (1 - a) + c * a
    return img


bx.sky = sky
_flame = fx.flame


def flame(n: int, *where) -> tuple:
    """A flame that repeats with the clip, so it is never faded (two shapes over each other show as a ghost) and never jumps."""
    return _flame(n, *where, half=True)


fx.flame = flame


def shrink(a: np.ndarray) -> np.ndarray:
    return a.reshape(H, 4, W, 4, -1).mean((1, 3))


class Layers(beachpack.Layers):
    def __init__(self, folder: Path):
        self.folder = folder
        self._poses: dict = {}
        near = self._near("depth")
        env = self._load("env")
        alpha = shrink(env[..., 3:])[..., 0]
        rows = np.arange(H)[:, None]
        self.sky = (alpha < 0.5) & (rows < bx.HORIZON)
        self.r0 = bx.shoreline(near[-TOP:]) - TOP                # beachfx looks for the sand in the wide picture's rows
        self.ground = (alpha < 0.5) | (near >= 12.0)
        self.ground[:bx.HORIZON + 1] = False
        self.haze_f = self._haze(near, alpha)
        self.haze = bgloop.G.srgb_to_linear(np.array((34, 96, 90)))
        self.env = self._display(env)
        self.front = self._load("front")
        self.grass = self._load("grass")

    def _near(self, name: str) -> np.ndarray:
        z = np.load(self.folder / f"{name}.npz")["z"]
        return np.where(np.isfinite(z), z, 1e5).reshape(H, 4, W, 4).min((1, 3))

    @staticmethod
    def _haze(near: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        return np.where(alpha > 0.01, 1.0 - np.exp(-np.maximum(np.minimum(near, 400.0) - 13.0, 0) / 320.0), 0.0)

    def pose(self, name: str) -> np.ndarray:
        """The headland is behind the keeper here, so each of his poses needs its own distances: with the resting pose's, the
        headland he leans away from would lose its haze and leave a dark copy of him."""
        if not name.startswith("keeper-") or name in self._poses:
            return super().pose(name)
        resting = self.haze_f
        rgba = self._load(name)
        self.haze_f = self._haze(self._near("depth-" + name[len("keeper-"):]), shrink(rgba[..., 3:])[..., 0])
        self._poses[name] = self._display(rgba)
        self.haze_f = resting
        return self._poses[name]

    def _display(self, rgba: np.ndarray) -> np.ndarray:
        small = shrink(rgba).astype(np.float64)
        a = np.clip(small[..., 3:], 0.0, 1.0)
        rgb = scenepack.tone(small[..., :3] / np.maximum(a, 1e-6))
        f = self.haze_f[..., None]
        rgb = rgb * (1 - f) + self.haze * f
        return np.concatenate([bgloop.G.linear_to_srgb(rgb) * a, a], axis=-1)

    def over(self, img: np.ndarray, rgba: np.ndarray) -> None:
        small = shrink(rgba).astype(np.float64)
        a = np.clip(small[..., 3:], 0.0, 1.0)
        disp = scenepack.tone(small[..., :3] / np.maximum(a, 1e-6))
        img[:] = img * (1 - a) + bgloop.G.linear_to_srgb(disp) * a

    def swayed_grass(self, n: int) -> np.ndarray:
        out = np.zeros_like(self.grass)
        lift = np.clip((1150 - np.arange(H * 4)) / 260.0, 0, 1) ** 1.6
        for x0, x1, cycles, phase in ((0, W * 2, 12, 0.0), (W * 2, W * 4, 14, 2.3)):         # even, so the grass comes round with the clip
            s = math.sin(2 * math.pi * cycles * n / fx.FRAMES + phase) + 0.3 * math.sin(2 * math.pi * cycles * 3 * n / fx.FRAMES + phase * 2)
            shift = np.round(9.0 * s * lift).astype(int)
            for v in np.unique(shift):
                sel = shift == v
                out[sel, x0:x1] = np.roll(self.grass[sel], int(v), axis=1)[:, x0:x1]
        return out


beachpack.CAT_BREATH = 90               # 5 breaths in 30 s, so the cat comes round with the clip (the keeper's 75 frames already do)


def state(n: int) -> tuple:
    """(keeper pose, frames since the stick landed or -1, cat pose) at frame n of the Short."""
    pose, sparks, cat = "idle", -1, "rest"
    k = n - FEED_AT
    if 0 <= k < beachpack.CLIPS["feed"][0]:
        pose = scenepack.pose_at(k, beachpack.CLIPS["feed"][1])
    if k >= beachpack.SPARKS_AFTER:
        sparks = k - beachpack.SPARKS_AFTER
    k = n - FLICK_AT
    if 0 <= k < beachpack.CLIPS["flick"][0]:
        p = scenepack.pose_at(k, beachpack.CLIPS["flick"][1])
        cat = p if p != "idle" else "rest"
    return pose, sparks, cat


def picture(lay: Layers, n: int, frames: int) -> np.ndarray:
    pose, sparks, cat = state(n)
    img = lay.frame(n, pose, sparks, cat)
    xf = int(round(XF * fx.FPS))
    if n < xf:                          # water, sparks and smoke do not repeat in half a cycle: fade them in from what follows the last frame
        w = n / xf
        img = lay.frame(n + frames, pose, sparks, cat) * (1 - w) + img * w
    return img


def quantiser(lay: Layers, frames: int):
    sample = [picture(lay, n, frames) for n in list(range(0, frames, 30)) + [FEED_AT + 14, FEED_AT + 24, FLICK_AT + 22]]
    pal = scenepack.palette_for(sample, beachpack.SEEDS, beachpack.PALETTE_SIZE)
    q, _ = scenepack.quantiser(pal)
    return lambda img: pal[q(img)]


def enlarge(a: np.ndarray) -> Image.Image:
    return Image.fromarray(a.astype(np.uint8)).resize((W * SCALE, H * SCALE), Image.NEAREST)


def video(lay: Layers, q, frames: int, out: Path) -> None:
    cmd = [lg.FFMPEG, "-hide_banner", "-loglevel", "warning", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-video_size", f"{W * SCALE}x{H * SCALE}",
           "-framerate", str(fx.FPS), "-i", "pipe:0", "-vf", "fps=30,format=yuv420p", *lg.X264, str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for n in range(frames):
        p.stdin.write(enlarge(q(picture(lay, n, frames))).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg video encode failed")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True)
    ap.add_argument("--stills", default="")
    ap.add_argument("--frames", default="0")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    lay = Layers(Path(a.layers))
    frames = int(round(SECONDS * fx.FPS))
    q = quantiser(lay, frames)
    if a.stills:
        out = Path(a.stills)
        out.mkdir(parents=True, exist_ok=True)
        for n in (int(x) for x in a.frames.split(",")):
            enlarge(q(picture(lay, n, frames))).save(out / f"f{n:04d}.png")
        return
    out = Path(a.out).resolve()
    work = out.parent / (out.name + ".work")
    work.mkdir(parents=True, exist_ok=True)
    cls = themes.get("keeper")
    seed = 409                                                      # longform.py's default for this theme: the sound of the long video
    total = SECONDS + lg.LOOP_XF
    tracks = lg.plan_tracks(cls, total, seed, lg.music_cfg(cls, "chiptune"))
    theme = cls(seed, total, bpm_at=lg.bpm_lookup(tracks), options={"bg": "code"})
    lg.audio_stage(theme, tracks, total, work, True, 2, False, loop_tail=lg.LOOP_XF, sound="chiptune", bed_on=True, seed=seed)
    video(lay, q, frames, work / "video.mp4")
    lg.mux_stage(work, SECONDS, out)
    enlarge(q(picture(lay, FEED_AT + 20, frames))).save(out.with_name(out.stem + "-thumb.jpg"), quality=92)
    print(json.dumps(json.loads((work / "audio.json").read_text()), indent=1))
    lg.clean_work(work)


if __name__ == "__main__":
    main()
