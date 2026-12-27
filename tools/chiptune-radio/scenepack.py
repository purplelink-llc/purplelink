"""Packs the snowy-traveler layers from blender/snowy_traveler.py into a background loop bgloop.load() can play.

    python3.12 scenepack.py --layers DIR [--name snowy-traveler-v2]        the whole loop and its action clips
    python3.12 scenepack.py --layers DIR --stills OUT --frames 0,450       only a few frames as PNGs, for looking at (no loop is written)

The sibling of bgloop.build for a scene with a still camera and no road: the Blender layers are stills and character poses, and the flame,
embers, smoke, snow, stars and swaying pines are added here (snowfx.py), all with whole cycles per loop.

The loop itself holds only the traveler at rest. The two actions (a head tilt, feeding the fire) are packed beside it in actions.npz: the box
of pixels each one changes, baked at several points of the loop (CLIP_STARTS), so the theme can play one at any of those points whenever it
likes, and everything else moving in the box (flame, snow, scarf) still matches the frames round it.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import bgloop
import snowfx as fx

NAME = "snowy-traveler-v2"
SCARF_PHASES, DOG_PHASES = 8, 12
SCARF_CYCLES = 37                  # flutters of the scarf and cloak edge per loop: one in 1.6 s
BREATH = 60                        # frames a breath takes: 4 s
# one pass of the loop with both actions in it: the palette is taken from these frames (the look the owner approved)
PALETTE_ACTIONS = ((195, "tilt1"), (200, "tilt2"), (262, "tilt1"), (267, "idle"), (570, "reach1"), (576, "reach2"), (618, "reach1"), (624, "idle"))
SPARKS_FRAMES = 45
# an action as (length in frames, (frame, pose) steps from its start); sparks and the log sound come SPARKS_AFTER frames into a feeding
CLIPS = {"tilt": (72, ((0, "tilt1"), (5, "tilt2"), (67, "tilt1"))), "feed": (54, ((0, "reach1"), (6, "reach2"), (48, "reach1")))}
SPARKS_AFTER = 8
# the loop frames each clip is baked at, 6 s apart; none runs over the end of the loop
CLIP_STARTS = {"tilt": tuple(range(15, fx.FRAMES, 90)), "feed": tuple(range(30, fx.FRAMES, 90))}
# palette entries that must survive k-means: the fire's bands, embers, snow, the warm and cool ends
SEEDS = [c for _, c in fx.FLAME_BANDS] + [(255, 176, 52), (168, 52, 28), (228, 238, 255), (184, 202, 244), (122, 146, 204), (236, 238, 226),
                                          (9, 12, 34), (16, 26, 62), (32, 52, 100), (62, 86, 140),
                                          (168, 92, 44), (122, 62, 34), (112, 34, 36), (74, 22, 30)]
PALETTE_SIZE = 60
EXPOSURE = 1.35
HAZE_START, HAZE_D = 13.0, 150.0


def pose_at(n: int, steps: tuple) -> str:
    pose = "idle"
    for start, p in steps:
        if n >= start:
            pose = p
    return pose


def tone(x: np.ndarray) -> np.ndarray:
    """Scene-linear to display-linear: a soft shoulder, so the firelit snow goes amber and never flat white."""
    y = 1.0 - np.exp(-EXPOSURE * np.maximum(x, 0.0))
    return np.clip(y * 1.06 - 0.004, 0.0, 1.0)


def shrink(a: np.ndarray) -> np.ndarray:
    return a.reshape(180, 4, 320, 4, -1).mean((1, 3))


class Layers:
    def __init__(self, folder: Path):
        self.folder = folder
        self._poses: dict = {}
        env = self._load("env")
        z = np.load(folder / "depth.npz")["z"]
        self.alpha = shrink(env[..., 3:])[..., 0]
        near = np.where(np.isfinite(z), z, 1e5).reshape(180, 4, 320, 4).min((1, 3))
        self.sky = self.alpha < 0.5
        gradient = fx.sky_gradient()
        fx.moon(gradient)
        self.sky_lin = bgloop.G.srgb_to_linear(gradient)
        haze = bgloop.G.srgb_to_linear(np.array((52, 76, 130)))
        self.haze_f = np.where(self.alpha > 0.01, 1.0 - np.exp(-np.maximum(np.minimum(near, 400.0) - HAZE_START, 0) / HAZE_D), 0.0)
        self.haze = haze
        self.env = self._display(env)
        self.front = self._load("front")
        self.pines = self._load("pines")
        self.near_stuff = near < 8.9

    def _load(self, name: str) -> np.ndarray:
        return np.load(self.folder / f"{name}.npz")["rgba"].astype(np.float32)

    def _display(self, rgba: np.ndarray) -> np.ndarray:
        """One full Blender image to art-pixel sRGB floats over the sky, with haze on the distance."""
        small = shrink(rgba).astype(np.float64)
        a = small[..., 3:]
        rgb = tone(small[..., :3] / np.maximum(a, 1e-6))
        f = self.haze_f[..., None]
        rgb = rgb * (1 - f) + self.haze * f
        disp = rgb * a + self.sky_lin * (1 - a)
        return bgloop.G.linear_to_srgb(disp)

    def pose(self, name: str) -> np.ndarray:
        if name not in self._poses:
            self._poses[name] = self._display(self._load(name))
        return self._poses[name]

    def characters(self, n: int, pose: str = "idle") -> np.ndarray:
        n %= fx.FRAMES
        img = self.env.copy()
        for name in (f"traveler-{pose}-{(n * SCARF_CYCLES * SCARF_PHASES // fx.FRAMES) % SCARF_PHASES}",
                     f"dog{int((n % BREATH) / BREATH * DOG_PHASES):02d}"):
            img += self.pose(name) - self.env              # only what that pose changed, so the two never cut each other off
        np.clip(img, 0, 255, out=img)
        return img

    def over(self, img: np.ndarray, rgba: np.ndarray) -> None:
        small = shrink(rgba).astype(np.float64)
        a = small[..., 3:]
        disp = tone(small[..., :3] / np.maximum(a, 1e-6))
        img[:] = img * (1 - a) + bgloop.G.linear_to_srgb(disp) * a

    def swayed_pines(self, n: int) -> np.ndarray:
        """The framing pines with their tips bending: each row of the full-size layer slides sideways, more the higher it is."""
        out = np.empty_like(self.pines)
        rows = np.arange(720)
        lift = np.clip((600 - rows) / 600.0, 0, 1) ** 2
        for x0, x1, cycles, phase in ((0, 640, 7, 0.0), (640, 1280, 9, 2.3)):
            s = math.sin(2 * math.pi * cycles * n / fx.FRAMES + phase) + 0.35 * math.sin(2 * math.pi * cycles * 3 * n / fx.FRAMES + phase * 2)
            shift = np.round(10.0 * s * lift).astype(int)
            for v in np.unique(shift):
                sel = shift == v
                out[sel, x0:x1] = np.roll(self.pines[sel], int(v), axis=1)[:, x0:x1]
        return out

    def frame(self, n: int, pose: str = "idle", sparks: int = -1) -> np.ndarray:
        """Art-pixel sRGB floats [180,320,3] of loop frame n, the traveler in this pose; sparks: frames since a stick landed, or -1."""
        img = self.characters(n, pose)
        fx.stars(img, n, self.sky)
        fx.snow(img, n, "far")
        fx.smoke(img, n)
        rgb, a = fx.flame(n)
        yy, xx = np.mgrid[0:180, 0:320]
        glow = np.exp(-(((xx - fx.FIRE_X) / 40.0) ** 2 + ((yy - (fx.FIRE_BASE - 30)) / 36.0) ** 2))
        img += glow[..., None] * np.array((46.0, 20.0, 2.0)) * 0.75
        pool = np.exp(-(((xx - fx.FIRE_X) / 52.0) ** 2 + ((yy - fx.FIRE_BASE) / 17.0) ** 2))          # amber on the snow round the pit
        img *= 1.0 - pool[..., None] * np.array((0.0, 0.10, 0.34))
        img = img * (1 - a[..., None]) + rgb * a[..., None]
        self.over(img, self.front)
        fx.embers(img, n)
        if 0 <= sparks < SPARKS_FRAMES:
            fx.burst(img, sparks / SPARKS_FRAMES)
        fx.snow(img, n, "mid")
        self.over(img, self.swayed_pines(n))
        fx.snow(img, n, "near")
        return np.clip(img, 0, 255)

    def action_frame(self, kind: str, start: int, k: int) -> np.ndarray:
        """Frame k of the action `kind` begun at loop frame `start`."""
        return self.frame(start + k, pose_at(k, CLIPS[kind][1]), k - SPARKS_AFTER if kind == "feed" else -1)


def clips(lay: "Layers", q, idx: np.ndarray, kinds: dict = CLIPS, starts: dict = CLIP_STARTS) -> dict:
    """Every action at every start: {kind}_box = y0, y1, x0, x1 of all it ever changes, {kind}_{start} = [frames, h, w] palette indices."""
    out = {}
    for kind, (length, _) in kinds.items():
        full = {s: np.stack([q(lay.action_frame(kind, s, k)) for k in range(length)]) for s in starts[kind]}
        changed = np.zeros((180, 320), bool)
        for s, frames in full.items():
            changed |= (frames != idx[s:s + length]).any(0)
        ys, xs = np.nonzero(changed)
        y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        out[f"{kind}_box"] = np.array((y0, y1, x0, x1))
        for s, frames in full.items():
            out[f"{kind}_{s}"] = frames[:, y0:y1, x0:x1].astype(np.uint8)
        print(f"CLIPS {kind}: box {x1 - x0}x{y1 - y0} at {x0},{y0}", flush=True)
    return out


def palette_sample(lay: "Layers", step: int) -> list:
    out = []
    for n in range(0, fx.FRAMES, step):
        sparks = n - 578
        out.append(lay.frame(n, pose_at(n, PALETTE_ACTIONS), sparks if 0 <= sparks < SPARKS_FRAMES else -1))
    return out


def palette_for(frames: list, seeds: list = SEEDS, size: int = PALETTE_SIZE) -> np.ndarray:
    keep = bgloop.SEED_COLOURS
    bgloop.SEED_COLOURS = seeds
    try:
        return bgloop.build_palette(np.round(np.concatenate(frames)).astype(np.uint8), size)
    finally:
        bgloop.SEED_COLOURS = keep


def quantiser(pal: np.ndarray):
    lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
    step = bgloop.palette_step(pal)
    return (lambda img: bgloop.quantise(img, pal, lab, step)), step


def build(folder: Path, name: str) -> dict:
    lay = Layers(folder)
    pal = palette_for(palette_sample(lay, 37))
    q, step = quantiser(pal)
    idx = np.empty((fx.FRAMES, 180, 320), dtype=np.uint8)
    for n in range(fx.FRAMES):
        idx[n] = q(lay.frame(n))
        if n % 100 == 0:
            print(f"FRAME {n}", flush=True)
    seam = float(np.sqrt(np.mean((pal[q(lay.frame(fx.FRAMES))].astype(np.float64) - pal[idx[0]]) ** 2)) / 255.0)
    # dither shimmer: open sky and still snow should not change; count the pixels that differ from one frame to the next
    changed = float((idx != np.roll(idx, -1, 0)).mean())
    print(f"seam RMS {seam:.4%}, {changed:.2%} of pixels change each frame", flush=True)
    if seam > bgloop.SEAM_MAX:
        sys.exit(f"the loop does not join: {seam:.3%} RMS")
    depth = np.repeat(np.where(lay.sky, 255, 0).astype(np.uint8)[None], fx.FRAMES, 0)
    meta = {"seam_rms": round(seam, 6), "changed_per_frame": round(changed, 6), "palette_step": round(step, 2),
            "blender": os.environ.get("BLENDER_VERSION", "5.2.3"), "scene": "blender/snowy_traveler.py", "assets": []}
    dest = bgloop.root() / name
    dest.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dest / "actions.npz", **clips(lay, q, idx))
    meta["actions_sha256"] = bgloop._sha(dest / "actions.npz")
    man = bgloop.write_loop(bgloop.root() / name, idx, pal, depth, None, None, None, None, fx.FIRE_BASE, meta, fps=fx.FPS)
    Image.fromarray(pal[idx[0]]).resize((960, 540), Image.NEAREST).save(bgloop.root() / name / "frame0.png")
    print(json.dumps(man, indent=1))
    return man


def stills(folder: Path, out: Path, frames: list) -> None:
    lay = Layers(folder)
    pal = palette_for(palette_sample(lay, 150))
    q, _ = quantiser(pal)
    out.mkdir(parents=True, exist_ok=True)
    for n in frames:
        im = Image.fromarray(pal[q(lay.frame(n))])
        im.resize((1280, 720), Image.NEAREST).save(out / f"f{n:04d}.png")
        im.resize((160, 90), Image.BOX).resize((640, 360), Image.NEAREST).save(out / f"f{n:04d}-small.png")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True)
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
