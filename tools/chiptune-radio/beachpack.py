"""Packs the beach-keeper layers from blender/beach_keeper.py into a background loop bgloop.load() can play.

    python3.12 beachpack.py --layers DIR [--name beach-keeper-v1]          the whole loop and its action clips
    python3.12 beachpack.py --layers DIR --stills OUT --frames 0,450       only a few frames as PNGs, for looking at (no loop is written)

The sibling of scenepack.py, whose tone curve, quantiser and clip baking it uses. The difference is that the sky and the sea behind this scene
move, so every Blender picture is kept as colour plus coverage and laid over beachfx.py's background frame by frame.

The loop itself holds the keeper and the cat at rest. The actions (a sip from the mug, a look out to sea, feeding the fire, the cat's ear or
tail) are packed beside it in actions.npz, the same way as scenepack.py's.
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

import beachfx as bx
import bgloop
import scenepack
import snowfx as fx

NAME = "beach-keeper-v1"
BREATHS, CAT_PHASES = 4, 12
KEEPER_BREATH, CAT_BREATH = 75, 60          # frames per breath
SPARKS_FRAMES, SPARKS_AFTER = 45, 8
# an action as (length in frames, (frame, pose) steps from its start). "flick" is the cat's; the rest are the keeper's.
CLIPS = {"sip": (84, ((0, "sip1"), (7, "sip2"), (62, "sip1"), (72, "idle"), (84, "idle"))),
         "look": (120, ((0, "look1"), (8, "look2"), (104, "look1"))),
         "feed": (54, ((0, "reach1"), (6, "reach2"), (48, "reach1"))),
         "flick": (45, ((0, "ear"), (5, "rest"), (10, "ear"), (16, "rest"), (20, "tail1"), (25, "tail2"), (35, "tail1"), (41, "rest")))}
# the loop frames each clip is baked at, 6 s apart; none runs over the end of the loop
CLIP_STARTS = {k: tuple(s for s in range(o, fx.FRAMES, 90) if s + CLIPS[k][0] <= fx.FRAMES)
               for k, o in (("sip", 15), ("look", 45), ("feed", 30), ("flick", 60))}
# one pass of the loop with every action in it, for the palette
PALETTE_ACTIONS = {"sip": 195, "flick": 330, "feed": 480, "look": 675}
SEEDS = [c for _, c in fx.FLAME_BANDS] + [(255, 176, 52), (168, 52, 28), (3, 14, 22), (6, 30, 38), (12, 56, 58), (26, 86, 78), (52, 118, 100),
                                          bx.SHEET, bx.FOAM, bx.LACE, (240, 190, 40), (176, 126, 30), (206, 160, 108), (150, 104, 70),
                                          (96, 64, 48), (226, 222, 210), (92, 94, 110), (150, 52, 42), (226, 244, 200),
                                          (222, 178, 24), (156, 126, 14), (108, 90, 16), (250, 214, 70),       # the oilskin's own ramp
                                          (196, 110, 46), (132, 66, 30), (232, 214, 186), (40, 46, 50), (172, 146, 116)]        # the ginger cat
PALETTE_SIZE = 96


class Layers:
    def __init__(self, folder: Path):
        self.folder = folder
        self._poses: dict = {}
        z = np.load(folder / "depth.npz")["z"]
        near = np.where(np.isfinite(z), z, 1e5).reshape(180, 4, 320, 4).min((1, 3))
        env = self._load("env")
        alpha = scenepack.shrink(env[..., 3:])[..., 0]
        self.sky = (alpha < 0.5) & (np.arange(180)[:, None] < bx.HORIZON)
        self.r0 = bx.shoreline(near)
        self.ground = (alpha < 0.5) | (near >= 12.0)
        self.ground[:bx.HORIZON + 1] = False
        self.haze_f = np.where(alpha > 0.01, 1.0 - np.exp(-np.maximum(np.minimum(near, 400.0) - 13.0, 0) / 320.0), 0.0)
        self.haze = bgloop.G.srgb_to_linear(np.array((34, 96, 90)))
        self.open = (alpha < 0.5) & (np.arange(180)[:, None] < self.r0[None, :])              # sky or sea: a ship may show here
        self.env = self._display(env)
        self.front = self._load("front")
        self.grass = self._load("grass")

    def _load(self, name: str) -> np.ndarray:
        return np.load(self.folder / f"{name}.npz")["rgba"].astype(np.float32)

    def _display(self, rgba: np.ndarray) -> np.ndarray:
        """One Blender image as art pixels [180,320,4]: sRGB colour already multiplied by coverage, and the coverage."""
        small = scenepack.shrink(rgba).astype(np.float64)
        a = np.clip(small[..., 3:], 0.0, 1.0)
        rgb = scenepack.tone(small[..., :3] / np.maximum(a, 1e-6))
        f = self.haze_f[..., None]
        rgb = rgb * (1 - f) + self.haze * f
        return np.concatenate([bgloop.G.linear_to_srgb(rgb) * a, a], axis=-1)

    def pose(self, name: str) -> np.ndarray:
        if name not in self._poses:
            self._poses[name] = self._display(self._load(name))
        return self._poses[name]

    def characters(self, n: int, pose: str = "idle", cat: str = "rest") -> np.ndarray:
        n %= fx.FRAMES
        img = self.env.copy()
        for name in (f"keeper-{pose}-{int((n % KEEPER_BREATH) / KEEPER_BREATH * BREATHS)}",
                     f"cat-{cat}-{int((n % CAT_BREATH) / CAT_BREATH * CAT_PHASES):02d}"):
            img += self.pose(name) - self.env              # only what that pose changed, so the two never cut each other off
        np.clip(img[..., 3], 0.0, 1.0, out=img[..., 3])
        np.clip(img[..., :3], 0.0, 255.0 * img[..., 3:], out=img[..., :3])
        return img

    def over(self, img: np.ndarray, rgba: np.ndarray) -> None:
        small = scenepack.shrink(rgba).astype(np.float64)
        a = np.clip(small[..., 3:], 0.0, 1.0)
        disp = scenepack.tone(small[..., :3] / np.maximum(a, 1e-6))
        img[:] = img * (1 - a) + bgloop.G.linear_to_srgb(disp) * a

    def swayed_grass(self, n: int) -> np.ndarray:
        """The dune grass leaning with the breeze: each row of the full-size layer slides sideways, more the higher it is."""
        out = np.zeros_like(self.grass)
        lift = np.clip((716 - np.arange(720)) / 260.0, 0, 1) ** 1.6
        for x0, x1, cycles, phase in ((0, 640, 11, 0.0), (640, 1280, 13, 2.3)):
            s = math.sin(2 * math.pi * cycles * n / fx.FRAMES + phase) + 0.3 * math.sin(2 * math.pi * cycles * 3 * n / fx.FRAMES + phase * 2)
            shift = np.round(9.0 * s * lift).astype(int)
            for v in np.unique(shift):
                sel = shift == v
                out[sel, x0:x1] = np.roll(self.grass[sel], int(v), axis=1)[:, x0:x1]
        return out

    def frame(self, n: int, pose: str = "idle", sparks: int = -1, cat: str = "rest") -> np.ndarray:
        """Art-pixel sRGB floats [180,320,3] of loop frame n; sparks: frames since a stick landed, or -1."""
        layer = self.characters(n, pose, cat)
        img = bx.background(n, self.r0, self.sky) * (1 - layer[..., 3:]) + layer[..., :3]
        bx.shore(img, n, self.r0, self.ground)
        bx.beam(img, n, self.sky)
        fx.smoke(img, n, bx.FIRE_X, bx.FIRE_BASE)
        rgb, a = fx.flame(n, bx.FIRE_X, bx.FIRE_BASE, bx.FLAME_H, bx.FLAME_HW)
        bx.fire_light(img)
        img = img * (1 - a[..., None]) + rgb * a[..., None]
        self.over(img, self.front)
        fx.embers(img, n, bx.FIRE_X, bx.FIRE_BASE)
        if 0 <= sparks < SPARKS_FRAMES:
            fx.burst(img, sparks / SPARKS_FRAMES, bx.FIRE_X, bx.FIRE_BASE)
        self.over(img, self.swayed_grass(n))
        return np.clip(img, 0, 255)

    def action_frame(self, kind: str, start: int, k: int) -> np.ndarray:
        """Frame k of the action `kind` begun at loop frame `start`."""
        pose = scenepack.pose_at(k, CLIPS[kind][1])
        if kind == "flick":
            return self.frame(start + k, cat=pose if pose != "idle" else "rest")
        return self.frame(start + k, pose, k - SPARKS_AFTER if kind == "feed" else -1)


def palette_sample(lay: Layers, step: int) -> list:
    out = [lay.frame(n) for n in range(0, fx.FRAMES, step)]
    for kind, start in PALETTE_ACTIONS.items():
        for k in (2, CLIPS[kind][0] // 3, CLIPS[kind][0] // 2):
            out.append(lay.action_frame(kind, start, k))
    return out


def build(folder: Path, name: str) -> dict:
    lay = Layers(folder)
    pal = scenepack.palette_for(palette_sample(lay, 45), SEEDS, PALETTE_SIZE)
    q, step = scenepack.quantiser(pal)
    idx = np.empty((fx.FRAMES, 180, 320), dtype=np.uint8)
    for n in range(fx.FRAMES):
        idx[n] = q(lay.frame(n))
        if n % 100 == 0:
            print(f"FRAME {n}", flush=True)
    seam = float(np.sqrt(np.mean((pal[q(lay.frame(fx.FRAMES))].astype(np.float64) - pal[idx[0]]) ** 2)) / 255.0)
    changed = float((idx != np.roll(idx, -1, 0)).mean())
    print(f"seam RMS {seam:.4%}, {changed:.2%} of pixels change each frame", flush=True)
    if seam > bgloop.SEAM_MAX:
        sys.exit(f"the loop does not join: {seam:.3%} RMS")
    depth = np.repeat(np.where(lay.open, 255, 0).astype(np.uint8)[None], fx.FRAMES, 0)          # loop.sky(n): where the theme may draw the ship
    meta = {"seam_rms": round(seam, 6), "changed_per_frame": round(changed, 6), "palette_step": round(step, 2),
            "blender": os.environ.get("BLENDER_VERSION", "5.2.3"), "scene": "blender/beach_keeper.py", "assets": []}
    dest = bgloop.root() / name
    dest.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dest / "actions.npz", **scenepack.clips(lay, q, idx, CLIPS, CLIP_STARTS))
    meta["actions_sha256"] = bgloop._sha(dest / "actions.npz")
    man = bgloop.write_loop(dest, idx, pal, depth, None, None, None, None, int(bx.FIRE_BASE), meta, fps=fx.FPS)
    Image.fromarray(pal[idx[0]]).resize((960, 540), Image.NEAREST).save(dest / "frame0.png")
    print(json.dumps(man, indent=1))
    return man


def stills(folder: Path, out: Path, frames: list, pose: str = "idle", cat: str = "rest") -> None:
    lay = Layers(folder)
    pal = scenepack.palette_for(palette_sample(lay, 150), SEEDS, PALETTE_SIZE)
    q, _ = scenepack.quantiser(pal)
    out.mkdir(parents=True, exist_ok=True)
    for n in frames:
        im = Image.fromarray(pal[q(lay.frame(n, pose, -1, cat))])
        tag = f"f{n:04d}" + ("" if pose == "idle" else f"-{pose}") + ("" if cat == "rest" else f"-{cat}")
        im.resize((1280, 720), Image.NEAREST).save(out / f"{tag}.png")
        im.resize((168, 95), Image.BOX).resize((672, 380), Image.NEAREST).save(out / f"{tag}-small.png")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True)
    ap.add_argument("--name", default=NAME)
    ap.add_argument("--stills", default="")
    ap.add_argument("--frames", default="0")
    ap.add_argument("--pose", default="idle")
    ap.add_argument("--cat", default="rest")
    a = ap.parse_args(argv)
    if a.stills:
        stills(Path(a.layers), Path(a.stills), [int(x) for x in a.frames.split(",")], a.pose, a.cat)
    else:
        build(Path(a.layers), a.name)


if __name__ == "__main__":
    main()
