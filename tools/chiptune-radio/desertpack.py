"""Draws the desert camp from blender/desert_camp.py's layers: the night sky with its Milky Way, the far mesa, the flame and the sparks,
then the 320x180 palette picture.

    python3.12 desertpack.py --layers DIR --comp a|b --out FILE.png [--frame N]     writes FILE.png (1920x1080) and FILE-160.png
    python3.12 desertpack.py --layers DIR --loop [--name desert-camp-v1]            the 900-frame loop and its action clips
    python3.12 desertpack.py --layers DIR --poses OUT                               a full-size still of every action, to look at

The traveller and the camel come from Blender, one picture per pose (desertpose.py). Every moving thing repeats a whole number of times in the
900-frame loop. The shooting star is not in the loop: themes/desert.py draws it, so that it does not come back every minute.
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
import desertcomps
import desertpose
import rainpack
import scenepack
import snowfx as fx

W, H = 320, 180
SEEDS = [c for _, c in fx.FLAME_BANDS] + [(255, 176, 52), (168, 52, 28), (10, 9, 34), (18, 16, 52), (32, 26, 76), (54, 40, 96),
                                          (92, 56, 100), (128, 124, 168), (222, 228, 255), (38, 62, 176), (22, 32, 104), (242, 232, 210),
                                          (236, 160, 44), (178, 38, 52), (40, 150, 150), (206, 150, 88), (128, 76, 44), (198, 128, 86),
                                          (168, 90, 56), (96, 46, 40), (228, 160, 96), (44, 26, 40)]
PALETTE_SIZE = 96
DITHER = 0.45
HAZE = np.array((88.0, 46.0, 62.0))
NAME = "desert-camp-v1"
PALETTE_FILE = Path(__file__).with_name("desert_palette.json")   # the approved picture's colours
POSE_FLOOR = 7.0                     # of 255: smaller differences between a pose and the rest are the renderer's
CLIPS = {kind: (length, None) for kind, (_, length, _) in desertpose.ACTIONS.items()}
# the loop frames each clip is baked at, 10 s apart; none runs over the end of the loop
CLIP_STARTS = {k: tuple(s for s in range(o, fx.FRAMES, 150) if s + CLIPS[k][0] <= fx.FRAMES)
               for k, o in (("sip", 60), ("ear", 75), ("gaze", 120), ("chew", 90))}


def sky(comp: dict) -> tuple:
    """(the sky without its stars, [(x, y, strength, colour, twinkles a loop, phase)])."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    stops = ((0, (9, 8, 32)), (30, (19, 17, 56)), (58, (36, 28, 82)), (80, (66, 42, 98)), (96, (112, 66, 104)), (180, (112, 66, 104)))
    rows = yy[:, 0] + 0.5
    g = np.stack([np.interp(rows, [s[0] for s in stops], [s[1][k] for s in stops]) for k in range(3)], -1)
    img = np.repeat(g[:, None, :], W, axis=1)
    # the Milky Way: a soft broad band with a brighter clumped core and a dark lane down it
    x0, y0, x1, y1 = comp["milky"]
    length = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    along = (xx - x0) * ux + (yy - y0) * uy
    across = -(xx - x0) * uy + (yy - y0) * ux + 7.0 * (fx.noise(along / 30.0, along / 47.0, 4) - 0.5)
    clump = fx.noise(xx / 13.0, yy / 11.0, 8) * 0.65 + fx.noise(xx / 5.0, yy / 5.0, 9) * 0.35
    band = np.exp(-(across / 22.0) ** 2) * np.clip(clump * 1.5 - 0.15, 0, 1)
    core = np.exp(-(across / 9.0) ** 2) * np.clip(fx.noise(xx / 8.0, yy / 8.0, 12) * 2.0 - 0.6, 0, 1)
    lane = np.exp(-((across + 2.0 + 5.0 * (fx.noise(along / 12.0, along / 19.0, 15) - 0.5)) / 3.2) ** 2)
    fade = np.clip((92.0 - yy) / 30.0, 0, 1)
    glow = (band * 0.55 + core * 0.45) * (1 - 0.6 * lane) * fade
    img += glow[..., None] * np.array((76.0, 62.0, 96.0))
    r = np.random.default_rng(17)

    stars: list = []
    tw = np.random.default_rng(23)

    def dot(x: int, y: int, a: float, colour=(222, 228, 255)) -> None:
        if 0 <= x < W and 0 <= y < 92:
            # most stars hold still; some breathe slowly, 2 to 6 s a time and a whole number of times in the loop
            turns = int(tw.integers(10, 31)) if tw.random() < (0.9 if a >= 0.8 else 0.22) else 0
            stars.append((x, y, float(a), colour, turns, float(tw.random() * 2 * math.pi)))

    tints = ((222, 228, 255), (255, 232, 200), (190, 208, 255), (238, 240, 255))
    for _ in range(420):                                           # faint ones, thick along the band
        t, off = r.uniform(0, length), r.normal(0, 11.0)
        dot(int(x0 + ux * t - uy * off), int(y0 + uy * t + ux * off), r.uniform(0.18, 0.55), tints[r.integers(4)])
    for _ in range(230):
        x, y = int(r.integers(0, W)), int(r.random() ** 1.15 * 88)
        dot(x, y, r.uniform(0.25, 0.85), tints[r.integers(4)])
    for _ in range(16):                                            # the few bright ones, as small crosses
        x, y = int(r.integers(6, W - 6)), int(r.random() * 66 + 3)
        dot(x, y, 1.0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            dot(x + dx, y + dy, 0.45)
    return img, stars


def shine(back: np.ndarray, stars: list, n: int) -> None:
    for x, y, a, colour, turns, phase in stars:
        if turns:
            a *= 0.72 + 0.28 * math.sin(2 * math.pi * turns * (n % fx.FRAMES) / fx.FRAMES + phase)
        back[y, x] += (np.array(colour, dtype=np.float64) - back[y, x]) * a


def mesa(img: np.ndarray, comp: dict) -> None:
    """A far flat-topped hill and a low line of dunes, flat colour with a few beds of stone."""
    def fill(points: list) -> np.ndarray:
        m = Image.new("1", (W, H))
        ImageDraw.Draw(m).polygon(points, fill=1)
        return np.array(m)

    top = comp["mesa"]
    pts = [(x, y) for x, y in top]
    hill = fill(pts + [(pts[-1][0], 180), (pts[0][0], 180)])
    yy, xx = np.mgrid[0:H, 0:W]
    img[hill] = (44, 27, 62)
    beds = hill & (fx.noise(xx / 90.0, yy / 3.0, 6) > 0.6)
    img[beds] = (58, 34, 70)
    crest = hill & ~np.roll(hill, 1, 0)
    img[crest] = (104, 66, 108)
    dunes = [(-2, 97)] + [(x, 95 - 4.0 * math.sin(x / 41.0 + 1.0) - 2.0 * math.sin(x / 17.0)) for x in range(0, 326, 6)] + [(322, 180), (-2, 180)]
    low = fill(dunes)
    img[low] = (58, 34, 60)
    img[low & ~np.roll(low, 1, 0)] = (102, 60, 84)


GLASS_AREA = (150, 215, 102, 142)     # art pixels: x from, x to, y from, y to
OUTLINE_FROM = 0.5
GLASS_LIP, GLASS_EDGE = (246.0, 226.0, 176.0), (74.0, 30.0, 18.0)


def largest(mask: np.ndarray) -> np.ndarray:
    """The biggest 4-connected patch of a mask."""
    left, best = set(zip(*np.nonzero(mask))), set()
    while left:
        patch, todo = set(), [left.pop()]
        while todo:
            y, x = todo.pop()
            patch.add((y, x))
            for n in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if n in left:
                    left.remove(n)
                    todo.append(n)
        if len(patch) > len(best):
            best = patch
    out = np.zeros_like(mask)
    for y, x in best:
        out[y, x] = True
    return out


class Layers:
    def __init__(self, folder: Path, comp: dict):
        self.folder, self.comp = folder, comp
        self._poses: dict = {}
        self.haze = self._haze(folder / "depth.npz")
        self.haze_bare = self._haze(folder / "depthbare.npz")     # behind the traveller and the camel
        self.bare = self._display(folder / "bare.npz")
        self.env = self._display(folder / "env.npz")
        self.front = self._display(folder / "front.npz")
        self.back, self.stars = sky(comp)
        before = self.back.copy()
        mesa(self.back, comp)
        self.air = (self.back == before).all(-1) & (np.arange(H)[:, None] < 92)    # not the hill, not the dunes
        self.sky_mask = self.air & (self.env[..., 3] < 0.02) & (self.front[..., 3] < 0.02)
        fc, fd = comp["fire"]
        self.fire = (fc, desertcomps.HORIZON + 630.0 / fd) + comp["flame"]
        cx, base, height, hw = self.fire
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
        self.glow = np.exp(-(((xx - cx) / (hw * 1.5)) ** 2 + ((yy - (base - height * 0.40)) / (height * 0.55)) ** 2))[..., None]
        flat = np.array([[desertpose.GLASS + (1.0,), desertpose.RIM + (1.0,)]], np.float32).repeat(4, 0).repeat(4, 1)     # one art pixel each
        self.glass_colours = rainpack.display(flat)[0][0]
        self.glass_glow = self.glow[self._glass(self.env)].mean()       # the fire's light on the glass where it rests

    def _haze(self, path: Path) -> np.ndarray:
        z = np.load(path)["z"]
        near = np.where(np.isfinite(z), z, 1e5).reshape(H, 4, W, 4).min((1, 3))
        return np.where(near < 1e5, 1.0 - np.exp(-np.maximum(np.minimum(near, 400.0) - 14.0, 0) / 40.0), 0.0)[..., None]

    def _display(self, path: Path) -> np.ndarray:
        """sRGB already multiplied by coverage, with the coverage as a fourth channel."""
        rgb, a = rainpack.display(np.load(path)["rgba"].astype(np.float32))
        return np.concatenate([rgb * a, a], axis=-1)

    def _glass(self, layer: np.ndarray) -> np.ndarray:
        """The pixels of a layer that are wholly glass or rim."""
        hit = [(np.abs(layer[..., :3] - c).max(-1) < 8.0) for c in self.glass_colours]
        out = np.zeros(layer.shape[:2], bool)
        x0, x1, y0, y1 = GLASS_AREA                     # the hand's way from the knee to the mouth: sand elsewhere has the same colours
        out[y0:y1, x0:x1] = ((hit[0] | hit[1]) & (layer[..., 3] > 0.97))[y0:y1, x0:x1]
        return out

    def _edges(self, layer: np.ndarray, haze: np.ndarray, p: dict) -> np.ndarray:
        """A lifted glass crosses the face and the collar: one art pixel of pale rim at its top and a dark edge round the rest, so it
        still reads as a glass there. Returns the pixels that are the glass and its rim."""
        glass = self._glass(layer)
        if not glass.any():
            return glass
        body = largest(glass)                                       # a stray pixel of the same colour gets no outline
        t = math.radians(desertpose.SIP_TILT) * desertpose.drink(p)
        yy, xx = np.mgrid[0:H, 0:W]
        along = xx * math.sin(t) - yy * math.cos(t)                  # towards the mouth of the glass, which leans to the drinker
        top = along[body].max()
        rim = body & (along > top - 1.0)
        near = np.zeros_like(body)
        near[1:] |= body[:-1]
        near[:-1] |= body[1:]
        near[:, 1:] |= body[:, :-1]
        near[:, :-1] |= body[:, 1:]
        edge = near & ~body & (along <= top - 1.0)                  # not between the rim and the lips
        for where, colour in ((rim, GLASS_LIP), (edge, GLASS_EDGE)):
            layer[where] = colour + (1.0,)
            haze[where] = 0.0
        return glass

    def pose(self, group: str, p: dict) -> np.ndarray:
        """What this pose changes against the rest of the scene."""
        name = desertpose.name(group, p)
        if name not in self._poses:
            delta = self._display(self.folder / f"{name}.npz") - self.env
            scale = np.array((1.0, 1.0, 1.0, 255.0))
            delta[~((np.abs(delta) * scale).max(-1) > POSE_FLOOR)] = 0.0
            self._poses[name] = delta
        return self._poses[name]

    def frame(self, n: int, who: dict | None = None, camel: dict | None = None) -> np.ndarray:
        """Art-pixel sRGB floats [180,320,3] of loop frame n, at rest unless a pose is given."""
        n %= fx.FRAMES
        layer = self.env.copy()
        haze = self.haze.copy()
        for group, p in (("camel", camel), ("who", who)):
            delta = self.pose(group, p or desertpose.idle(group, n))
            moved = np.any(delta != 0, -1)
            layer[moved] = self.env[moved] + delta[moved]
            # a pixel a pose changes takes its own haze: none on the figure (it is near), the background's where it has moved away
            figure = (np.abs(layer - self.bare) * np.array((1.0, 1.0, 1.0, 255.0))).max(-1) > POSE_FLOOR
            haze[moved & figure] = 0.0
            haze[moved & ~figure] = self.haze_bare[moved & ~figure]
        lifted = who is not None and who["sip"] > OUTLINE_FROM       # past halfway up, so the knee pose stays as it was
        held = self._edges(layer, haze, who) if lifted else self._glass(layer)
        a = np.clip(layer[..., 3:], 0.0, 1.0)
        rgb = np.clip(layer[..., :3], 0.0, 255.0 * a) / np.maximum(a, 1e-6)
        rgb = rgb * (1 - haze) + HAZE * haze
        back = self.back.copy()
        shine(back, [s for s in self.stars if self.air[s[1], s[0]]], n)
        img = rgb * a + back * (1 - a)

        cx, base, height, hw = self.fire
        flick = 1.0 + 0.08 * math.sin(2 * math.pi * 97 * n / fx.FRAMES) + 0.05 * math.sin(2 * math.pi * 211 * n / fx.FRAMES)
        glow = self.glow.copy()
        glow[held] = self.glass_glow                      # held in the hand: the same colour wherever it is
        img += glow * np.array((40.0, 19.0, 2.0)) * flick
        fx.embers(img, n, cx, base - 6)
        flame_rgb, flame_a = fx.flame(n, cx, base, height, hw)
        img = img * (1 - flame_a[..., None]) + flame_rgb * flame_a[..., None]
        img = img * (1 - self.front[..., 3:]) + self.front[..., :3]
        return np.clip(img, 0, 255)

    def action_frame(self, kind: str, start: int, k: int) -> np.ndarray:
        """Frame k of the action `kind` begun at loop frame `start`."""
        return self.frame(start + k, **{desertpose.ACTIONS[kind][0]: desertpose.pose(kind, k)})


def compose(folder: Path, comp: dict, n: int = 210) -> np.ndarray:
    lay = Layers(folder, comp)
    lay._poses.update({desertpose.name(g, desertpose.idle(g, n)): np.zeros((H, W, 4)) for g in ("who", "camel")})   # stills: at rest
    return lay.frame(n)


def quantiser():
    pal = np.array(json.loads(PALETTE_FILE.read_text()), dtype=np.uint8)
    lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
    step = bgloop.palette_step(pal) * DITHER
    return pal, step, (lambda img: bgloop.quantise(img, pal, lab, step))


def check_apart(lay: Layers) -> None:
    """The traveller's and the camel's poses must never change the same pixel."""
    moved = {g: np.zeros((H, W), bool) for g in ("who", "camel")}
    for group, p in desertpose.every_pose().values():
        moved[group] |= np.any(lay.pose(group, p) != 0, -1)
    both = int((moved["who"] & moved["camel"]).sum())
    print(f"POSES traveller {int(moved['who'].sum())} px, camel {int(moved['camel'].sum())} px, shared {both} px", flush=True)


def build(folder: Path, comp: dict, name: str) -> dict:
    lay = Layers(folder, comp)
    check_apart(lay)
    pal, step, q = quantiser()
    idx = np.empty((fx.FRAMES, H, W), dtype=np.uint8)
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
    depth = np.repeat(np.where(lay.sky_mask, 255, 0).astype(np.uint8)[None], fx.FRAMES, 0)      # 255: open sky, for the shooting star
    meta = {"seam_rms": round(seam, 6), "palette_step": round(float(step), 2), "blender": os.environ.get("BLENDER_VERSION", "5.2.3"),
            "scene": "blender/desert_camp.py", "composition": "a", "assets": []}
    dest = bgloop.root() / name
    dest.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dest / "actions.npz", **scenepack.clips(lay, q, idx, CLIPS, CLIP_STARTS))
    meta["actions_sha256"] = bgloop._sha(dest / "actions.npz")
    man = bgloop.write_loop(dest, idx, pal, depth, None, None, None, None, int(desertcomps.HORIZON), meta, fps=fx.FPS)
    print(json.dumps(man, indent=1))
    return man


def pose_stills(folder: Path, comp: dict, out: Path) -> None:
    lay = Layers(folder, comp)
    pal, _, q = quantiser()
    out.mkdir(parents=True, exist_ok=True)
    for label, kind, k in (("sip-up", "sip", 9), ("sip-drink", "sip", 30), ("gaze", "gaze", 60), ("chew-turn", "chew", 18), ("chew-jaw", "chew", 24),
                           ("ear", "ear", 3), ("blink", "ear", 27)):
        Image.fromarray(pal[q(lay.action_frame(kind, CLIP_STARTS[kind][0], k))]).resize((1920, 1080), Image.NEAREST).save(out / f"{label}.png")
    Image.fromarray(pal[q(lay.frame(0))]).resize((1920, 1080), Image.NEAREST).save(out / "rest.png")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True, metavar="DIR")
    ap.add_argument("--comp", default="a", choices=sorted(desertcomps.COMPS))
    ap.add_argument("--out", metavar="FILE.png")
    ap.add_argument("--frame", type=int, default=210, help="which frame of the flame")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--name", default=NAME)
    ap.add_argument("--poses", metavar="DIR")
    ap.add_argument("--palette", action="store_true", help="take the palette file from the picture at rest (only when the picture is approved anew)")
    a = ap.parse_args(argv)
    comp = desertcomps.COMPS[a.comp]
    if a.palette:
        pal = scenepack.palette_for([compose(Path(a.layers), comp, a.frame)], SEEDS, PALETTE_SIZE)
        PALETTE_FILE.write_text(json.dumps(np.asarray(pal).astype(int).tolist()) + "\n")
    if a.loop:
        build(Path(a.layers), comp, a.name)
    elif a.poses:
        pose_stills(Path(a.layers), comp, Path(a.poses))
    if a.out:
        img = compose(Path(a.layers), comp, a.frame)
        pal = scenepack.palette_for([img], SEEDS, PALETTE_SIZE)
        lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
        art = Image.fromarray(pal[bgloop.quantise(img, pal, lab, bgloop.palette_step(pal) * DITHER)])
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        big = art.resize((1920, 1080), Image.NEAREST)
        big.save(out)
        big.resize((160, 90), Image.LANCZOS).save(out.with_name(out.stem + "-160.png"))


if __name__ == "__main__":
    main()
