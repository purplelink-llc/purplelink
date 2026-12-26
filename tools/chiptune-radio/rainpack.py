"""Stills for the rainy-forest scene: blender/rain_musician.py's layers plus the flame, the rain, the drips off the lip and the mist.

    python3.12 rainpack.py --layers DIR --out DIR --beside THUMB THUMB
                                                            composition-b2.png (1920x1080) and sheet-b2-320.png

Nothing here animates yet: one still, shown at 320 px beside the thumbnails of the earlier scenes.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import bgloop
import scenepack
import snowfx as fx

# Where the flame stands (column, base row, height, half width), the lip, the opening in the rock and the top of the mug, as in
# blender/rain_musician.py's COMP.
COMP = dict(fire=(128.0, 145.0, 108.0, 45.0),
            opening=[(-20, 186), (-20, 30), (16, 16), (60, 7), (120, 4), (168, 14), (198, 36), (213, 68), (218, 108), (214, 186)],
            lip=[(0, 24), (16, 19), (60, 10), (120, 7), (168, 17), (198, 39), (212, 68)], mug=(209, 74))
SEEDS = [c for _, c in fx.FLAME_BANDS] + [(255, 176, 52), (168, 52, 28), (4, 14, 20), (10, 30, 38), (20, 52, 60), (38, 82, 88), (70, 120, 126),
                                          (150, 196, 200), (58, 30, 40), (120, 66, 44), (166, 104, 62), (116, 62, 140), (172, 96, 150),
                                          (236, 226, 196), (206, 84, 30), (206, 140, 70), (228, 158, 116), (222, 158, 82), (134, 66, 34),
                                          (176, 86, 184), (214, 232, 222), (62, 156, 134)]
PALETTE_SIZE = 96
DITHER = 0.45                        # of the usual ordered dither: less of a checkerboard on the lit rock
FRAME = 7                            # the flame's frame in the still
MIST = np.array((46.0, 88.0, 96.0))
BEHIND_LIP = 11.8                    # metres: rain and mist show only on what is farther than the rock
RAIN_FLOOR = 122                     # art row: below this is the dry floor of the shelter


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


def rain(img: np.ndarray, open_air: np.ndarray, near: np.ndarray, lip: list) -> None:
    streaks(img, open_air & (near > 24.0), 620, (2, 4), (96.0, 148.0, 156.0), 0.34, 1)
    streaks(img, open_air, 300, (4, 8), (150.0, 196.0, 202.0), 0.50, 2)
    # drips along the lip only: a bead under the edge and a drop just below it
    r = np.random.default_rng(3)
    cols, rows = [p[0] for p in lip], [p[1] for p in lip]
    for c in np.arange(min(cols) + 5, max(cols) - 2, 11.0):
        x = int(c + r.uniform(-5, 5))
        if not 0 <= x < 320:
            continue
        top = int(np.interp(x, cols, rows)) + 2
        for y in range(top, min(top + 18, 179)):                         # under the boulders' real edge, wherever it fell
            if near[y, x] > BEHIND_LIP:
                top = y
                break
        drop = top + int(r.uniform(5, 30))
        for y, n in ((top, int(r.integers(1, 4))), (drop, int(r.integers(2, 4)))):
            for k in range(n):
                if y + k < 178 and near[y + k, x] > BEHIND_LIP:
                    img[y + k, x] += (np.array((214.0, 244.0, 244.0)) - img[y + k, x]) * (0.62 + 0.36 * k / n)
    # splashes on the wet ground outside
    for x, y in zip(r.integers(2, 318, 34), r.integers(RAIN_FLOOR - 10, RAIN_FLOOR, 34)):
        for dx, dy, a in ((-1, 0, 0.3), (1, 0, 0.3)):
            if open_air[y + dy, x + dx]:
                img[y + dy, x + dx] += (np.array((150.0, 200.0, 204.0)) - img[y + dy, x + dx]) * a


def steam(img: np.ndarray, x: int, y: int) -> None:
    for k, dx in enumerate((0, 1, 1, 0, -1, -1, 0, 1, 2)):
        for xx in (x + dx, x + dx + 4 if k < 6 else x + dx):
            img[y - k * 2 - 2:y - k * 2, xx] += (np.array((226.0, 226.0, 220.0)) - img[y - k * 2 - 2:y - k * 2, xx]) * 0.42 * (1 - k / 11.0)


def compose(folder: Path, comp: dict) -> np.ndarray:
    z = np.load(folder / "depth.npz")["z"]
    near = np.where(np.isfinite(z), z, 1e5).reshape(180, 4, 320, 4).min((1, 3))
    rgb, a = display(load(folder, "env"))
    far = np.minimum(near, 500.0)
    f = (1.0 - np.exp(-np.maximum(far - 13.0, 0) / 48.0))[..., None]
    yy, xx = np.mgrid[0:180, 0:320].astype(np.float64)
    rgb = rgb * (1 - f) + MIST * f
    for row, deep, start, seed, amount in ((106.0, 14.0, 14.0, 11, 0.62), (78.0, 9.0, 26.0, 29, 0.50)):    # two bands of mist between the trunks
        wisps = fx.noise(xx / 34.0, yy / 7.0, seed)
        low = (np.exp(-(((yy - row) / deep) ** 2)) * np.clip((wisps - 0.30) * 2.0, 0, 1) * np.clip((near - start) / 10.0, 0, 1))[..., None]
        rgb += (np.array((96.0, 146.0, 150.0)) - rgb) * low * amount
    img = rgb * a + sky() * (1 - a)
    # wet ground outside: broken pale streaks
    wet = (near > BEHIND_LIP) & (yy > 112) & (yy < RAIN_FLOOR + 6) & (a[..., 0] > 0.5)
    glint = fx.noise(xx / 7.0, yy / 1.6, 17) > 0.72
    img[wet & glint] += (np.array((110.0, 150.0, 150.0)) - img[wet & glint]) * 0.30
    mask = Image.new("1", (320, 180))
    ImageDraw.Draw(mask).polygon(comp["opening"], fill=1)
    open_air = np.array(mask) & (near > BEHIND_LIP) & (yy < RAIN_FLOOR)
    rain(img, open_air, near, comp["lip"])                                 # before the fire, so the flame stands in front of it

    cx, base, height, hw = comp["fire"]
    glow = np.exp(-(((xx - cx) / (hw * 1.25)) ** 2 + ((yy - (base - height * 0.38)) / (height * 0.45)) ** 2))
    img += glow[..., None] * np.array((34.0, 17.0, 2.0))
    fx.embers(img, FRAME + 30, cx, base - 6)                               # also behind the flame: sparks show only round it
    flame_rgb, flame_a = fx.flame(FRAME, cx, base, height, hw)
    img = img * (1 - flame_a[..., None]) + flame_rgb * flame_a[..., None]
    front, fa = display(load(folder, "front"))
    img = img * (1 - fa) + front * fa
    steam(img, *comp["mug"])
    return np.clip(img, 0, 255)


def quantised(img: np.ndarray) -> np.ndarray:
    pal = scenepack.palette_for([img], SEEDS, PALETTE_SIZE)
    lab = bgloop.srgb8_to_oklab(pal.astype(np.float64))
    return pal[bgloop.quantise(img, pal, lab, bgloop.palette_step(pal) * DITHER)]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--layers", required=True, metavar="DIR")
    ap.add_argument("--out", required=True)
    ap.add_argument("--beside", nargs=2, required=True, metavar=("THUMB_1", "THUMB_2"))
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    art = Image.fromarray(quantised(compose(Path(a.layers), COMP)))
    art.resize((1920, 1080), Image.NEAREST).save(out / "composition-b2.png")
    sheet = Image.new("RGB", (320 * 3 + 48, 180 + 24), (24, 24, 24))
    small = [Image.open(p).convert("RGB").resize((320, 180), Image.LANCZOS) for p in a.beside] + [art]
    for i, im in enumerate(small):
        sheet.paste(im, (12 + i * (320 + 12), 12))
    sheet.save(out / "sheet-b2-320.png")
    print("DONE", out)


if __name__ == "__main__":
    main()
