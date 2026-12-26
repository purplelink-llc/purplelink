"""Stills for the rainy-forest scene: blender/rain_musician.py's layers plus the flame, the rain, the drips off the lip and the mist.

    python3.12 rainpack.py --layers DIR_A DIR_B --out DIR        composition-a.png, composition-b.png (1920x1080) and sheet-320.png

Nothing here animates yet: one frame of each, to choose the composition from.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import bgloop
import scenepack
import snowfx as fx

# Where each composition's flame stands (column, base row, height, half width), its lip and the opening in the rock (rain shows nowhere
# else), as in blender/rain_musician.py's COMPS.
COMPS = {
    "a": dict(fire=(186.0, 142.0, 98.0, 39.0),
              opening=[(148, 186), (149, 128), (153, 92), (163, 66), (182, 48), (210, 37), (245, 31), (285, 34), (340, 26), (340, 186)], lip=[(153, 94), (163, 68), (182, 51), (210, 40), (245, 35), (285, 38), (320, 33)]),
    "b": dict(fire=(128.0, 145.0, 108.0, 45.0),
              opening=[(-20, 186), (-20, 62), (12, 42), (48, 28), (96, 20), (142, 25), (176, 40), (194, 66), (201, 98), (200, 132), (202, 186)], lip=[(0, 55), (12, 46), (48, 32), (96, 24), (142, 29), (176, 44), (192, 68), (197, 98)]),
}
SEEDS = [c for _, c in fx.FLAME_BANDS] + [(255, 176, 52), (168, 52, 28), (4, 14, 20), (10, 30, 38), (20, 52, 60), (38, 82, 88), (70, 120, 126),
                                          (150, 196, 200), (58, 30, 40), (120, 66, 44), (166, 104, 62), (116, 62, 140), (172, 96, 150),
                                          (236, 226, 196), (206, 84, 30), (206, 140, 70)]
PALETTE_SIZE = 96
DITHER = 0.45                        # of the usual ordered dither: less of a checkerboard on the lit rock
FRAME = 7                            # the flame's frame in the still
MIST = np.array((46.0, 88.0, 96.0))
BEHIND_LIP = 11.8                    # metres: rain and mist show only on what is farther than the rock


def load(folder: Path, name: str) -> np.ndarray:
    return np.load(folder / f"{name}.npz")["rgba"].astype(np.float32)


def sky() -> np.ndarray:
    v = np.linspace(0.0, 1.0, 180)[:, None, None]
    top, low = np.array((10.0, 28.0, 40.0)), np.array((52.0, 96.0, 102.0))
    return np.repeat(top + (low - top) * np.clip(v / 0.45, 0, 1), 320, 1)


def display(rgba: np.ndarray) -> tuple:
    small = scenepack.shrink(rgba).astype(np.float64)
    a = small[..., 3:]
    return bgloop.G.linear_to_srgb(scenepack.tone(small[..., :3] / np.maximum(a, 1e-6))), a


def streaks(img: np.ndarray, open_air: np.ndarray, count: int, length: tuple, colour, alpha: float, seed: int) -> None:
    r = np.random.default_rng(seed)
    for x, y, n in zip(r.uniform(0, 340, count), r.uniform(-8, 178, count), r.integers(length[0], length[1], count)):
        for k in range(n):
            xi, yi = int(x - k * 0.25), int(y + k)
            if 0 <= xi < 320 and 0 <= yi < 180 and open_air[yi, xi]:
                img[yi, xi] += (np.array(colour) - img[yi, xi]) * alpha * (0.45 + 0.55 * k / n)


def rain(img: np.ndarray, near: np.ndarray, lip: list) -> None:
    open_air = near > BEHIND_LIP
    streaks(img, near > 24.0, 520, (2, 4), (96.0, 148.0, 156.0), 0.34, 1)
    streaks(img, open_air, 250, (4, 8), (150.0, 196.0, 202.0), 0.50, 2)
    # drips off the lip: a bead under the edge, drops on their way down, a small splash where they land
    r = np.random.default_rng(3)
    cols, rows = [p[0] for p in lip], [p[1] for p in lip]
    for c in np.arange(min(cols) + 5, min(max(cols), 318), 9.0):
        x = int(c + r.uniform(-3, 3))
        if not 0 <= x < 320:
            continue
        top = int(np.interp(x, cols, rows)) + 2
        for y in range(top, min(top + 14, 179)):                         # under the boulders' real edge, wherever it fell
            if near[y, x] > 10.2:
                top = y
                break
        free = near[:, x] > 10.2
        for y, n in ((top, 2), (top + int(r.uniform(16, 44)), 4), (top + int(r.uniform(52, 92)), 5)):
            for k in range(n):
                if y + k < 178 and free[y + k]:
                    img[y + k, x] += (np.array((214.0, 244.0, 244.0)) - img[y + k, x]) * (0.62 + 0.36 * k / n)
        floor = int(r.uniform(150, 160))
        for dx, dy, a in ((-2, -1, 0.5), (-1, 0, 0.7), (1, 0, 0.7), (2, -1, 0.5), (0, -2, 0.6)):
            if 0 <= x + dx < 320 and near[floor + dy, x + dx] > 10.2:
                img[floor + dy, x + dx] += (np.array((150.0, 200.0, 204.0)) - img[floor + dy, x + dx]) * a


def compose(folder: Path, comp: dict) -> np.ndarray:
    z = np.load(folder / "depth.npz")["z"]
    near = np.where(np.isfinite(z), z, 1e5).reshape(180, 4, 320, 4).min((1, 3))
    rgb, a = display(load(folder, "env"))
    far = np.minimum(near, 500.0)
    f = (1.0 - np.exp(-np.maximum(far - 13.0, 0) / 48.0))[..., None]
    yy, xx = np.mgrid[0:180, 0:320].astype(np.float64)
    wisps = fx.noise(xx / 34.0, yy / 7.0, 11)                              # low mist lying between the trunks
    low = (np.exp(-(((yy - 108.0) / 16.0) ** 2)) * np.clip((wisps - 0.35) * 2.0, 0, 1) * np.clip((near - 14.0) / 10.0, 0, 1))[..., None]
    rgb = rgb * (1 - f) + MIST * f
    rgb += (np.array((88.0, 134.0, 140.0)) - rgb) * low * 0.55
    img = rgb * a + sky() * (1 - a)
    # wet ground outside: broken amber and pale streaks
    wet = (near > BEHIND_LIP) & (yy > 112) & (a[..., 0] > 0.5)
    glint = fx.noise(xx / 7.0, yy / 1.6, 17) > 0.72
    img[wet & glint] += (np.array((110.0, 150.0, 150.0)) - img[wet & glint]) * 0.30

    cx, base, height, hw = comp["fire"]
    glow = np.exp(-(((xx - cx) / (hw * 1.25)) ** 2 + ((yy - (base - height * 0.38)) / (height * 0.45)) ** 2))
    img += glow[..., None] * np.array((34.0, 17.0, 2.0))
    flame_rgb, flame_a = fx.flame(FRAME, cx, base, height, hw)
    img = img * (1 - flame_a[..., None]) + flame_rgb * flame_a[..., None]
    front, fa = display(load(folder, "front"))
    img = img * (1 - fa) + front * fa
    fx.embers(img, FRAME + 30, cx, base - 6)
    mask = Image.new("1", (320, 180))
    ImageDraw.Draw(mask).polygon(comp["opening"], fill=1)
    rain(img, np.where(np.array(mask) & (flame_a <= 0.2), near, 0.0), comp["lip"])     # not under the roof, not across the flame
    return np.clip(img, 0, 255)


def quantised(img: np.ndarray) -> np.ndarray:
    pal = scenepack.palette_for([img], SEEDS, PALETTE_SIZE)
    lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
    return pal[bgloop.quantise(img, pal, lab, bgloop.palette_step(pal) * DITHER)]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", nargs=2, required=True, metavar=("DIR_A", "DIR_B"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGB", (320 * 2 + 36, 180 + 24), (24, 24, 24))
    for i, (name, folder) in enumerate(zip(("a", "b"), a.layers)):
        art = Image.fromarray(quantised(compose(Path(folder), COMPS[name])))
        art.resize((1920, 1080), Image.NEAREST).save(out / f"composition-{name}.png")
        sheet.paste(art, (12 + i * (320 + 12), 12))
    sheet.save(out / "sheet-320.png")
    print("DONE", out)


if __name__ == "__main__":
    main()
