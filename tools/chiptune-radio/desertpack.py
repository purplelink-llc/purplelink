"""Draws the desert-camp stills from blender/desert_camp.py's layers: the night sky with its Milky Way, the far mesa, the flame and the
sparks, then the 320x180 palette picture scaled up.

    python3.12 desertpack.py --layers DIR --comp a|b --out FILE.png          writes FILE.png (1920x1080) and FILE-160.png

Stills only: nothing here makes a loop yet.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import bgloop
import desertcomps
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
HAZE = np.array((74.0, 44.0, 78.0))


def sky(comp: dict) -> np.ndarray:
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

    def dot(x: int, y: int, a: float, colour=(222, 228, 255)) -> None:
        if 0 <= x < W and 0 <= y < 92:
            img[y, x] += (np.array(colour, dtype=np.float64) - img[y, x]) * a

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
    return img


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
    beds = hill & (fx.noise(xx / 40.0, yy / 2.2, 6) > 0.58)
    img[beds] = (58, 34, 70)
    shade = hill & (fx.noise(xx / 3.0, yy / 26.0, 7) > 0.62)
    img[shade] = (34, 21, 52)
    crest = hill & ~np.roll(hill, 1, 0)
    img[crest] = (104, 66, 108)
    dunes = [(-2, 97)] + [(x, 95 - 4.0 * math.sin(x / 41.0 + 1.0) - 2.0 * math.sin(x / 17.0)) for x in range(0, 326, 6)] + [(322, 180), (-2, 180)]
    low = fill(dunes)
    img[low] = (58, 34, 60)
    img[low & ~np.roll(low, 1, 0)] = (102, 60, 84)


def compose(folder: Path, comp: dict, n: int = 210) -> np.ndarray:
    env = np.load(folder / "env.npz")["rgba"].astype(np.float32)
    front = np.load(folder / "front.npz")["rgba"].astype(np.float32)
    z = np.load(folder / "depth.npz")["z"]
    near = np.where(np.isfinite(z), z, 1e5).reshape(H, 4, W, 4).min((1, 3))
    rgb, a = rainpack.display(env)
    haze = (1.0 - np.exp(-np.maximum(np.minimum(near, 400.0) - 14.0, 0) / 40.0))[..., None]
    rgb = rgb * (1 - haze) + HAZE * haze
    back = sky(comp)
    mesa(back, comp)
    img = rgb * a + back * (1 - a)

    fc, fd = comp["fire"]
    height, hw = comp["flame"]
    base = desertcomps.HORIZON + 630.0 / fd
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    glow = np.exp(-(((xx - fc) / (hw * 1.5)) ** 2 + ((yy - (base - height * 0.40)) / (height * 0.55)) ** 2))
    img += glow[..., None] * np.array((40.0, 19.0, 2.0))
    fx.embers(img, n, fc, base - 6)
    flame_rgb, flame_a = fx.flame(n, fc, base, height, hw)
    img = img * (1 - flame_a[..., None]) + flame_rgb * flame_a[..., None]
    f_rgb, f_a = rainpack.display(front)
    img = img * (1 - f_a) + f_rgb * f_a
    return np.clip(img, 0, 255)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True, metavar="DIR")
    ap.add_argument("--comp", required=True, choices=sorted(desertcomps.COMPS))
    ap.add_argument("--out", required=True, metavar="FILE.png")
    ap.add_argument("--frame", type=int, default=210, help="which frame of the flame")
    a = ap.parse_args(argv)
    img = compose(Path(a.layers), desertcomps.COMPS[a.comp], a.frame)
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
