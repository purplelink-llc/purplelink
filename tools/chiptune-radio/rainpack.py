"""Packs the rainy-forest layers from blender/rain_musician.py into a background loop bgloop.load() can play.

    python3.12 rainpack.py --layers DIR [--name rain-musician-v1]          the whole loop and its action clips
    python3.12 rainpack.py --layers DIR --stills OUT --frames 0,450       only a few frames as PNGs, for looking at (no loop is written)

The sibling of beachpack.py. The rain, the drips off the lip, the flame and the sparks are drawn here, frame by frame; the musician and the
fox come from Blender, one picture per pose (rainpose.py). Every moving thing repeats a whole number of times in the 900-frame loop.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import bgloop
import rainpose
import scenepack
import snowfx as fx

NAME = "rain-musician-v1"
# Where the flame stands (column, base row, height, half width), the lip and the opening in the rock, as in
# blender/rain_musician.py's COMP.
COMP = dict(fire=(128.0, 145.0, 108.0, 45.0),
            opening=[(-20, 186), (-20, 30), (16, 16), (60, 7), (120, 4), (168, 14), (198, 36), (213, 68), (218, 108), (214, 186)],
            lip=[(0, 24), (16, 19), (60, 10), (120, 7), (168, 17), (198, 39), (212, 68)])
CLIPS = {kind: (length, None) for kind, (_, length, _) in rainpose.ACTIONS.items()}
# the loop frames each clip is baked at, 10 s apart; none runs over the end of the loop
CLIP_STARTS = {k: tuple(s for s in range(o, fx.FRAMES, 150) if s + CLIPS[k][0] <= fx.FRAMES)
               for k, o in (("look", 0), ("strum", 30), ("feed", 75), ("ear", 15), ("wake", 45))}
# one pass of the loop with every action in it, for the palette
PALETTE_ACTIONS = {"look": 150, "strum": 330, "feed": 525, "wake": 645, "ear": 165}
SEEDS = [c for _, c in fx.FLAME_BANDS] + [(255, 176, 52), (168, 52, 28), (4, 14, 20), (10, 30, 38), (20, 52, 60), (38, 82, 88), (70, 120, 126),
                                          (150, 196, 200), (58, 30, 40), (120, 66, 44), (166, 104, 62), (116, 62, 140), (172, 96, 150),
                                          (236, 226, 196), (206, 84, 30), (206, 140, 70), (228, 158, 116), (222, 158, 82), (134, 66, 34),
                                          (176, 86, 184), (214, 232, 222), (62, 156, 134)]
PALETTE_SIZE = 96
PALETTE_FILE = Path(__file__).with_name("rain_palette.json")
DITHER = 0.45                        # of the usual ordered dither: less of a checkerboard on the lit rock
MIST = np.array((46.0, 88.0, 96.0))
BEHIND_LIP = 11.8                    # metres: rain and mist show only on what is farther than the rock
RAIN_FLOOR = 122                     # art row: below this is the dry floor of the shelter
RAIN_SPAN = 200                      # rows a streak falls before it comes round again
FAR_FALLS, NEAR_FALLS = 18, 31       # times round in one loop
DRIP_PERIODS = (45, 60, 75, 90, 100, 150)      # frames between the drops of one drip; all divide the loop
POSE_FLOOR = 7.0                     # of 255: smaller differences between a pose and the empty scene are the renderer's, not the character's
FALL_FRAMES = 11                     # a drop's fall from the lip to the ground outside


class Layers:
    def __init__(self, folder: Path, comp: dict = COMP):
        self.folder, self.comp = folder, comp
        self._poses: dict = {}
        z = np.load(folder / "depth.npz")["z"]                      # the scene without the musician and the fox
        h, w = self.shape = comp.get("shape", (180, 320))           # the wide picture, or the Short's tall window (row 0 = art row `top`)
        self.top = top = comp.get("top", 0)
        self.floor = floor = RAIN_FLOOR - top
        self.near = near = np.where(np.isfinite(z), z, 1e5).reshape(h, 4, w, 4).min((1, 3))
        self.yy, self.xx = np.mgrid[0:h, 0:w].astype(np.float64)
        mask = Image.new("1", (w, h))
        ImageDraw.Draw(mask).polygon(comp["opening"], fill=1)
        self.open_air = np.array(mask) & (near > BEHIND_LIP) & (self.yy < floor)
        self.haze = (1.0 - np.exp(-np.maximum(np.minimum(near, 500.0) - 13.0, 0) / 48.0))[..., None]
        self.mist = []
        for row, deep, start, seed, amount in ((106.0, 14.0, 14.0, 11, 0.62), (78.0, 9.0, 26.0, 29, 0.50)):    # two bands of mist between the trunks
            wisps = fx.noise(self.xx / 34.0, self.yy / 7.0, seed)
            self.mist.append((np.exp(-(((self.yy - (row - top)) / deep) ** 2)) * np.clip((wisps - 0.30) * 2.0, 0, 1) * np.clip((near - start) / 10.0, 0, 1)
                              * amount)[..., None])
        self.glint = (near > BEHIND_LIP) & (self.yy > 112 - top) & (self.yy < floor + 6) & (fx.noise(self.xx / 7.0, self.yy / 1.6, 17) > 0.72)
        self.sky = sky(h, w, top)
        cx, base, height, hw = comp["fire"]
        self.glow = np.exp(-(((self.xx - cx) / (hw * 1.25)) ** 2 + ((self.yy - (base - height * 0.38)) / (height * 0.45)) ** 2))
        self.env = self._display(folder / "env.npz")[0]
        self.front = self._display(folder / "front.npz")[0]
        self._drops = _drops(near, comp["lip"], top)

    def _display(self, path: Path) -> tuple:
        """One Blender picture as art pixels: sRGB already multiplied by coverage with the coverage as a fourth channel, and (for a
        character's pose) where that character is, seen alone."""
        z = np.load(path)
        rgb, a = display(z["rgba"].astype(np.float32))
        alone = None
        if "alpha" in z.files:
            h, w = self.shape
            alone = z["alpha"].reshape(h, 4, w, 4).mean((1, 3)) > 96.0
        return np.concatenate([rgb * a, a], axis=-1), alone

    def pose(self, who: str, p: dict) -> tuple:
        name = rainpose.name(who, p)
        if name not in self._poses:
            img, alone = self._display(self.folder / f"{name}.npz")
            delta = img - self.env
            # only what that pose really changed: each render's soft shadows differ by a few levels all over, which the dither would show
            delta[~((np.abs(delta).max(-1) > POSE_FLOOR) | alone)] = 0.0
            self._poses[name] = (delta, alone)
        return self._poses[name]

    def frame(self, n: int, who: dict | None = None, fox: dict | None = None, sparks: int = -1) -> np.ndarray:
        """Art-pixel sRGB floats [180,320,3] (the Short: [384,216,3]) of loop frame n, at rest unless a pose is given; sparks: frames since a stick landed, or -1."""
        n %= fx.FRAMES
        layer = self.env.copy()
        dry = np.zeros(self.shape, dtype=bool)
        for group, p in (("who", who), ("fox", fox)):
            delta, alone = self.pose(group, p or rainpose.idle(group, n))
            layer += delta                                    # only what that pose changed, so the two never cut each other off
            dry |= alone
        a = np.clip(layer[..., 3:], 0.0, 1.0)
        rgb = np.clip(layer[..., :3], 0.0, 255.0 * a) / np.maximum(a, 1e-6)
        rgb = rgb * (1 - self.haze) + MIST * self.haze
        for low in self.mist:
            rgb += (np.array((96.0, 146.0, 150.0)) - rgb) * low
        img = rgb * a + self.sky * (1 - a)
        glint = self.glint & ~dry
        img[glint] += (np.array((110.0, 150.0, 150.0)) - img[glint]) * 0.30
        wet = self.open_air & ~dry
        rain(img, wet, self.near, n, self.floor)              # before the fire, so the flame stands in front of it
        drips(img, wet, self.near, self._drops, n, self.floor, self.top)

        cx, base, height, hw = self.comp["fire"]
        flick = 1.0 + 0.10 * math.sin(2 * math.pi * 97 * n / fx.FRAMES) + 0.07 * math.sin(2 * math.pi * 211 * n / fx.FRAMES)
        img += self.glow[..., None] * np.array((34.0, 17.0, 2.0)) * flick
        fx.embers(img, n, cx, base - 6)                       # also behind the flame: sparks show only round it
        flame_rgb, flame_a = fx.flame(n, cx, base, height, hw)
        img = img * (1 - flame_a[..., None]) + flame_rgb * flame_a[..., None]
        if 0 <= sparks < 45:
            fx.burst(img, sparks / 45, cx, base - 20)
        fa = self.front[..., 3:]
        img = img * (1 - fa) + self.front[..., :3]
        return np.clip(img, 0, 255)

    def action_frame(self, kind: str, start: int, k: int) -> np.ndarray:
        """Frame k of the action `kind` begun at loop frame `start`."""
        group = rainpose.ACTIONS[kind][0]
        sparks = k - rainpose.SPARKS_AT if kind == "feed" else -1
        return self.frame(start + k, sparks=sparks, **{group: rainpose.pose(kind, k)})


def sky(h: int = 180, w: int = 320, first_row: int = 0) -> np.ndarray:
    v = ((np.arange(h) + first_row) / 179.0)[:, None, None]
    top, low = np.array((10.0, 28.0, 40.0)), np.array((52.0, 96.0, 102.0))
    return np.repeat(top + (low - top) * np.clip(v / 0.45, 0, 1), w, 1)


def display(rgba: np.ndarray) -> tuple:
    small = rgba.reshape(rgba.shape[0] // 4, 4, rgba.shape[1] // 4, 4, -1).mean((1, 3)).astype(np.float64)     # scenepack.shrink, any size
    a = np.clip(small[..., 3:], 0.0, 1.0)
    return bgloop.G.linear_to_srgb(scenepack.tone(small[..., :3] / np.maximum(a, 1e-6))), a


def streaks(img: np.ndarray, wet: np.ndarray, n: int, count: int, length: tuple, falls: int, colour, alpha: float, seed: int,
            floor: int = RAIN_FLOOR) -> None:
    h, w = wet.shape
    span = max(RAIN_SPAN, floor + 78)                        # taller where there is more sky, with as many drops to the area and as fast
    count = round(count * w * span / (320 * RAIN_SPAN))
    r = np.random.default_rng(seed)
    x0, y0, size = r.uniform(0, w - 30, count), r.uniform(0, span, count), r.integers(length[0], length[1], count)
    y = (y0 + n * round(falls * RAIN_SPAN / span) * span / fx.FRAMES) % span
    x = x0 - 0.25 * y + 30.0 + (span - RAIN_SPAN) / 8        # slanting with the wind; a drop comes round to where it started
    col = np.array(colour)
    for k in range(length[1] - 1):
        sel = k < size
        xi = (x[sel] - k * 0.25).astype(int)
        yi = (y[sel] - 16 + k).astype(int)
        inside = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
        xi, yi, part = xi[inside], yi[inside], k / size[sel][inside]
        show = wet[yi, xi]
        xi, yi, part = xi[show], yi[show], part[show]
        img[yi, xi] += (col - img[yi, xi]) * (alpha * (0.45 + 0.55 * part))[:, None]


def rain(img: np.ndarray, wet: np.ndarray, near: np.ndarray, n: int, floor: int = RAIN_FLOOR) -> None:
    streaks(img, wet & (near > 24.0), n, 700, (2, 4), FAR_FALLS, (96.0, 148.0, 156.0), 0.34, 1, floor)
    streaks(img, wet, n, 340, (4, 8), NEAR_FALLS, (150.0, 196.0, 202.0), 0.46, 2, floor)
    r = np.random.default_rng(5)                             # small splashes on the wet ground outside
    for x, y, every, late in zip(r.integers(2, wet.shape[1] - 2, 60), r.integers(floor - 10, floor, 60), r.choice((15, 18, 20, 25, 30), 60),
                                 r.integers(0, 30, 60)):
        age = (n + late) % every
        if age < 3:
            for dx, dy in (((0, 0),) if age == 0 else ((-1, -1), (1, -1)) if age == 1 else ((-2, 0), (2, 0))):
                if wet[y + dy, x + dx]:
                    img[y + dy, x + dx] += (np.array((160.0, 208.0, 212.0)) - img[y + dy, x + dx]) * 0.42


def _drops(near: np.ndarray, lip: list, first_row: int = 0) -> list:
    """(column, row under the lip, period, offset) of each drip."""
    r = np.random.default_rng(3)
    cols, rows = [p[0] for p in lip], [p[1] for p in lip]
    out = []
    for c in np.arange(min(cols) + 5, max(cols) - 2, 11.0):
        x = int(c + r.uniform(-5, 5))
        every, late = int(r.choice(DRIP_PERIODS)), int(r.integers(0, 900))
        if not 0 <= x < near.shape[1]:
            continue
        top = int(np.interp(x, cols, rows)) + 2
        for y in range(top, min(top + 18, near.shape[0] - 1)):             # under the boulders' real edge, wherever it fell
            if near[y, x] > BEHIND_LIP:
                top = y
                break
        out.append((x, top, every, late))
    return out


def drips(img: np.ndarray, wet: np.ndarray, near: np.ndarray, drops: list, n: int, floor: int = RAIN_FLOOR, first_row: int = 0) -> None:
    """Each drip swells as a bead under the lip, lets go, falls faster and faster and splashes on the ground outside."""
    water = np.array((214.0, 244.0, 244.0))

    def dot(x: int, y: int, a: float) -> None:
        if 0 <= x < near.shape[1] and 0 <= y < near.shape[0] and near[y, x] > BEHIND_LIP and (wet[y, x] or y < 40 - first_row):
            img[y, x] += (water - img[y, x]) * a

    for x, top, every, late in drops:
        age = (n + late) % every
        fall = age - (every - FALL_FRAMES - 3)
        if fall < 0:                                          # the bead
            grow = age / (every - FALL_FRAMES - 3)
            dot(x, top, 0.30 + 0.45 * grow)
            if grow > 0.7:
                dot(x, top + 1, 0.55)
        elif fall < FALL_FRAMES:                              # falling: the tail lengthens with the speed
            y = top + (floor - 3 - top) * (fall / FALL_FRAMES) ** 2
            tail = 1 + fall // 3
            for k in range(tail + 1):
                dot(x, int(y) - k, 0.92 - 0.6 * k / (tail + 1))
        else:                                                 # the splash
            for dx, dy in (((-1, -1), (1, -1), (0, 0)) if fall == FALL_FRAMES else ((-3, -1), (3, -1), (-1, -2), (1, -2))):
                dot(x + dx, floor - 3 + dy, 0.6)


def palette_sample(lay: Layers, step: int) -> list:
    out = [lay.frame(n) for n in range(0, fx.FRAMES, step)]
    for kind, start in PALETTE_ACTIONS.items():
        for k in (CLIPS[kind][0] // 4, CLIPS[kind][0] // 2, 2 * CLIPS[kind][0] // 3):
            out.append(lay.action_frame(kind, start, k))
    return out


def build(folder: Path, name: str) -> dict:
    lay = Layers(folder)
    pal = np.array(json.loads(PALETTE_FILE.read_text()), dtype=np.uint8)     # the approved picture's colours: a re-rendered pose must not shift them
    lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
    step = bgloop.palette_step(pal) * DITHER
    q = lambda img: bgloop.quantise(img, pal, lab, step)
    idx = np.empty((fx.FRAMES, 180, 320), dtype=np.uint8)
    for n in range(fx.FRAMES):
        idx[n] = q(lay.frame(n))
        if n % 100 == 0:
            print(f"FRAME {n}", flush=True)
    seam = float(np.sqrt(np.mean((pal[q(lay.frame(fx.FRAMES))].astype(np.float64) - pal[idx[0]]) ** 2)) / 255.0)
    diffs = np.array([np.abs(pal[idx[n]].astype(np.float64) - pal[idx[(n + 1) % fx.FRAMES]]).mean() for n in range(fx.FRAMES)])
    print(f"seam RMS {seam:.4%}; change from the last frame to the first {diffs[-1]:.3f}, between other neighbours {np.median(diffs):.3f} "
          f"(largest {diffs[:-1].max():.3f})", flush=True)
    if seam > bgloop.SEAM_MAX:
        sys.exit(f"the loop does not join: {seam:.3%} RMS")
    depth = np.repeat(np.where(lay.open_air, 255, 0).astype(np.uint8)[None], fx.FRAMES, 0)
    meta = {"seam_rms": round(seam, 6), "palette_step": round(float(step), 2), "blender": os.environ.get("BLENDER_VERSION", "5.2.3"),
            "scene": "blender/rain_musician.py", "assets": []}
    dest = bgloop.root() / name
    dest.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dest / "actions.npz", **scenepack.clips(lay, q, idx, CLIPS, CLIP_STARTS))
    meta["actions_sha256"] = bgloop._sha(dest / "actions.npz")
    man = bgloop.write_loop(dest, idx, pal, depth, None, None, None, None, int(COMP["fire"][1]), meta, fps=fx.FPS)
    Image.fromarray(pal[idx[0]]).resize((960, 540), Image.NEAREST).save(dest / "frame0.png")
    print(json.dumps(man, indent=1))
    return man


def stills(folder: Path, out: Path, frames: list) -> None:
    lay = Layers(folder)
    pal = scenepack.palette_for(palette_sample(lay, 150), SEEDS, PALETTE_SIZE)
    lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
    out.mkdir(parents=True, exist_ok=True)
    for n in frames:
        im = Image.fromarray(pal[bgloop.quantise(lay.frame(n), pal, lab, bgloop.palette_step(pal) * DITHER)])
        im.resize((1920, 1080), Image.NEAREST).save(out / f"f{n:04d}.png")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True, metavar="DIR")
    ap.add_argument("--name", default=NAME)
    ap.add_argument("--stills", default="")
    ap.add_argument("--frames", default="0")
    a = ap.parse_args(argv)
    if a.stills:
        stills(Path(a.layers), Path(a.stills), [int(x) for x in a.frames.split(",")])
    else:
        build(Path(a.layers), a.name)


if __name__ == "__main__":
    main()
