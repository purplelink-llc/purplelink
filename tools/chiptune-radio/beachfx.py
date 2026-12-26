"""The moving things of the beach-keeper scene on the 320x180 art grid: the sky and sea, the waves and their foam, the glow on the wet sand, the
lighthouse beam and a distant ship. The flame, embers, smoke and twinkling stars are snowfx's.

Like snowfx, everything that goes into the loop is a pure function of the frame number n with whole cycles per loop. beachpack.py draws these into
the baked loop, themes/keeper.py uses the same code for its code-drawn fallback. Colours are sRGB floats 0..255.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

import snowfx as fx

W, H, FPS, FRAMES = fx.W, fx.H, fx.FPS, fx.FRAMES
TAU = fx.TAU
HORIZON = 70
FIRE_X, FIRE_BASE = 196.0, 142.0
FLAME_H, FLAME_HW = 76.0, 31.0
LAMP = (40.0, 19.0)                 # the lighthouse lantern, on the Blender tower
WAVES = 6                           # waves reaching the sand in one loop: one every 10 s
SWEEPS = 4                          # turns of the lighthouse beam in one loop: one every 15 s
RUNUP_PEAK = 0.34                   # the part of a wave's 10 s at which its water is highest up the sand (ambience.py's surf swells to it)
SHEET, FOAM, LACE = (46, 116, 112), (222, 240, 226), (150, 204, 192)


def sky() -> np.ndarray:
    """The still sky and the sea's ground colour: teal to deep green, a soft band of the milky way, small far stars."""
    stops = ((0, (3, 14, 22)), (24, (6, 30, 38)), (48, (12, 56, 58)), (64, (26, 86, 78)), (70, (52, 118, 100)),
             (71, (12, 52, 58)), (84, (10, 44, 52)), (112, (8, 32, 40)), (180, (8, 30, 36)))
    rows = np.arange(H) + 0.5
    g = np.stack([np.interp(rows, [s[0] for s in stops], [s[1][k] for s in stops]) for k in range(3)], -1)
    img = np.repeat(g[:, None, :], W, axis=1)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    across = ((yy - 6) - (xx - 150) * -0.20) / 13.0                             # a band falling from upper right to lower left
    milk = np.exp(-across ** 2) * fx.noise(xx / 9.0, yy / 6.0, 11) * (yy < 58) * np.clip((58 - yy) / 20.0, 0, 1)
    milk = np.floor(milk * 6) / 6.0
    img += milk[..., None] * np.array((18.0, 40.0, 40.0))
    r = np.random.default_rng(52)
    for _ in range(190):
        x, y = int(r.integers(0, W)), int(r.random() ** 1.3 * 62)
        c = np.array((150.0, 196.0, 186.0)) if r.random() < 0.8 else np.array((214.0, 222.0, 190.0))
        a = 0.18 + 0.45 * r.random() + 0.3 * math.exp(-across[y, x] ** 2)
        img[y, x] = img[y, x] * (1 - min(a, 0.8)) + c * min(a, 0.8)
    return img


def shoreline(near: np.ndarray) -> np.ndarray:
    """The art row where the sand begins, per column, from the depth of the Blender picture (`near`: nearest metres per art pixel)."""
    r0 = np.full(W, np.nan)
    for x in range(W):
        rows = np.nonzero((near[84:135, x] > 12.5) & (near[84:135, x] < 30.0))[0]
        if len(rows) and rows[0] > 6:                   # sand starting at the very top of the window is something else
            r0[x] = 84 + rows[0]
    have = ~np.isnan(r0)
    r0 = np.interp(np.arange(W), np.arange(W)[have], r0[have])
    pad = np.pad(r0, 5, mode="edge")
    med = np.array([np.median(pad[i:i + 11]) for i in range(W)])
    return np.convolve(np.pad(med, 3, mode="edge"), np.ones(7) / 7.0, mode="valid")


def _phase(n: int, x: np.ndarray) -> np.ndarray:
    """0..1 through a wave at each column; a wave arrives a little sooner in some places than others."""
    return (n % FRAMES * WAVES / FRAMES + 0.07 * np.sin(x * TAU / 190.0 + 1.0) + 0.04 * np.sin(x * TAU / 71.0)) % 1.0


def runup(p: np.ndarray) -> np.ndarray:
    """How far up the sand the water is, 0..1: it rushes in and draws back slowly."""
    up = np.sin(np.clip(p / RUNUP_PEAK, 0, 1) * math.pi / 2)
    down = np.cos(np.clip((p - RUNUP_PEAK) / (1 - RUNUP_PEAK), 0, 1) * math.pi / 2) ** 1.4
    return np.where(p < RUNUP_PEAK, up, down)


def _scroll(n: int, cycles: int) -> float:
    return (n % FRAMES) / FRAMES * 64.0 * cycles


def sea(img: np.ndarray, n: int, r0: np.ndarray) -> None:
    """Over the still sea: swell lines, two crests rolling in, and the light lying on the water."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    x = np.arange(W, dtype=np.float64)
    water = (yy > HORIZON) & (yy < r0[None, :] + 1)
    rel = np.clip((yy - HORIZON) / 40.0, 0, 1)                                  # 0 far, 1 near
    # long swell lines, closer together far out
    row = 9.0 * np.log1p(np.maximum(yy - HORIZON, 0) / 2.2)
    swell = fx.noise(xx / (7.0 + 14.0 * rel) + _scroll(n, 1), row * 1.6 - _scroll(n, 2), 13)
    img += ((swell > 0.70) & water)[..., None] * np.array((6.0, 30.0, 26.0)) * (0.5 + 0.5 * rel[..., None])
    img -= ((swell < 0.26) & water)[..., None] * np.array((2.0, 10.0, 10.0))
    p = _phase(n, x)
    broken = fx.noise(xx / 11.0 + _scroll(n, 2), yy / 3.0, 14)
    for k in (0, 1):                                                            # the crest about to land and the one behind it
        near = (p + (1 - k)) / 2.0                                              # 0 far out .. 1 at the sand
        crest = np.round(r0 - 1 - 25.0 * (1 - near) ** 1.2)
        d = yy - crest[None, :]
        cover = broken < 0.34 + 0.34 * near[None, :]
        a = np.clip(near[None, :] * 1.5 - 0.15, 0, 1)
        lit = (d == 0) & cover & water
        img[:] = np.where(lit[..., None], img * (1 - a[..., None] * 0.85) + np.array(LACE, dtype=np.float64) * (a[..., None] * 0.85), img)
        shade = (d == 1) & cover & water
        img -= shade[..., None] * np.array((5.0, 20.0, 20.0)) * a[..., None]
        big = (d == -1) & (broken < 0.12 + 0.3 * near[None, :]) & (near[None, :] > 0.6) & water
        img[:] = np.where(big[..., None], img * 0.4 + np.array(FOAM, dtype=np.float64) * 0.6, img)
    # glints: the sky low over the sea, and the lighthouse lamp lying on the water below it
    r = np.random.default_rng(61)
    for i in range(150):
        lamp = i < 26
        gx = int(LAMP[0] + r.normal(0, 2.5)) if lamp else int(r.integers(0, W))
        gy = int(HORIZON + 2 + r.random() ** (1.0 if lamp else 1.7) * 34)
        length, cyc, ph = int(r.integers(1, 4)), int(r.integers(9, 34)), r.uniform(0, TAU)
        tw = math.sin(TAU * cyc * (n % FRAMES) / FRAMES + ph)
        if tw < (0.0 if lamp else 0.55):
            continue
        colour = (236, 222, 160) if lamp else (110, 180, 168)
        for j in range(length):
            if 0 <= gx + j < W and gy < r0[gx + j]:
                fx._blend(img, gx + j, gy, colour, (0.75 if lamp else 0.6) * min(1.0, tw + 0.4))


def shore(img: np.ndarray, n: int, r0: np.ndarray, ground: np.ndarray) -> None:
    """The wet sand with the fire on it, then this moment's water and foam. `ground`: the pixels that are sand or sea, not something standing."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    x = np.arange(W, dtype=np.float64)
    reach = 8.0 + 3.0 * np.sin(x * TAU / 143.0 + 0.6) + 1.5 * np.sin(x * TAU / 47.0)
    p = _phase(n, x)
    d = yy - r0[None, :]                                                        # rows up the sand from the waterline
    wet = np.clip(1.0 - (d - reach[None, :]) / 6.0, 0, 1) * (d >= 0) * ground
    img[:] = img * (1 - wet[..., None] * 0.50) + np.array((20.0, 58.0, 60.0)) * (wet[..., None] * 0.50)
    # the fire in the wet sand: broken streaks under it, trembling
    r = np.random.default_rng(77)
    for _ in range(120):
        gx = int(FIRE_X + r.normal(0, 26))
        if not 0 <= gx < W - 4:
            continue
        gy = int(r0[gx] + r.random() ** 0.8 * 13)
        length, cyc, ph = int(r.integers(1, 5)), int(r.integers(23, 61)), r.uniform(0, TAU)
        tw = 0.5 + 0.5 * math.sin(TAU * cyc * (n % FRAMES) / FRAMES + ph)
        a = tw * math.exp(-(((gx - FIRE_X) / 42.0) ** 2))
        if a < 0.2:
            continue
        for j in range(length):
            if ground[gy, gx + j] and wet[gy, gx + j] > 0.3:
                fx._blend(img, gx + j, gy, (255, 156, 48) if tw > 0.8 else (206, 104, 40), min(0.9, a))
    height = reach * runup(p)
    edge = np.round(r0 + height)
    e = yy - edge[None, :]
    going_back = (p > RUNUP_PEAK)[None, :]
    fade = np.where(p < RUNUP_PEAK, 1.0, np.clip(1 - (p - RUNUP_PEAK) / 0.5, 0, 1))[None, :]
    sheet = (e <= 0) & (d >= 0) & ground
    img[:] = np.where(sheet[..., None], img * 0.45 + np.array(SHEET, dtype=np.float64) * 0.55, img)
    lace = fx.noise(xx / 3.2 + _scroll(n, 1), (yy - edge[None, :]) / 2.2 + _scroll(n, 3), 15)
    patch = sheet & (lace > np.where(going_back, 0.66, 0.54)) & (e > -6)
    img[:] = np.where(patch[..., None], img * (1 - fade[..., None] * 0.6) + np.array(LACE, dtype=np.float64) * (fade[..., None] * 0.6), img)
    line = ((e == 0) | ((e == -1) & (lace > 0.4))) & (d >= -1) & ground
    a = np.clip(0.25 + 0.7 * fade, 0, 0.95)[..., None]
    img[:] = np.where(line[..., None], img * (1 - a) + np.array(FOAM, dtype=np.float64) * a, img)


def beam(img: np.ndarray, n: int, sky_mask: np.ndarray) -> None:
    """The lighthouse's slow sweep: a wedge of light that shortens as it swings towards the viewer, then a flash in the lantern."""
    th = TAU * SWEEPS * (n % FRAMES) / FRAMES + 0.7
    c, s = math.cos(th), math.sin(th)                                            # s > 0: pointing our way
    lx, ly = LAMP
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    length = 12.0 + 190.0 * abs(c)
    along = (xx - lx) * (1 if c >= 0 else -1)
    across = yy - ly - along * 0.035
    half = 1.2 + np.maximum(along, 0) * (0.045 + 0.05 * max(s, 0.0))
    strength = 0.46 * (0.75 + 0.25 * s)
    a = np.where((along > 2) & (along < length), strength * np.clip(1 - along / length, 0, 1) ** 1.1 * np.clip(1.4 - np.abs(across) / half, 0, 1), 0.0)
    order = (np.array(((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))) + 0.5) / 16.0
    a = np.floor(a * 40 + 0.5 + 0.6 * (order[(yy % 4).astype(int), (xx % 4).astype(int)] - 0.5)) / 40.0 * sky_mask   # fine, lightly dithered steps
    img[:] = img * (1 - a[..., None]) + np.array((226.0, 244.0, 200.0)) * a[..., None]
    flash = max(0.0, s) ** 10
    dist = np.hypot(xx - lx, (yy - ly) * 1.15)
    halo = np.clip(1 - dist / (6.0 + 12.0 * flash), 0, 1) ** 2 * (0.30 + 0.62 * flash)
    img[:] = img * (1 - halo[..., None]) + np.array((255.0, 240.0, 190.0)) * halo[..., None]
    core = (np.abs(xx - lx) <= 1 + round(flash)) & (np.abs(yy - ly) <= 1)
    img[core] = (255, 250, 214)


def ship(age: float, direction: int) -> list:
    """A ship far out, its lamps creeping along the horizon: (x, y, colour, alpha) points; age 0..1 of its crossing of the open water right of
    the headland."""
    x = 140.0 + 160.0 * (age if direction > 0 else 1 - age)
    fade = min(1.0, age * 8, (1 - age) * 8)
    lamp, deck, red, shine = (255, 232, 170), (232, 240, 220), (255, 120, 90), (196, 168, 112)
    hull = (6, 16, 20)
    points = [(dx, 0, hull, 1.0) for dx in range(-6, 7)] + [(dx, -1, hull, 1.0) for dx in range(-7, 8)]                # the dark ship itself
    points += [(dx * direction, dy, hull, 1.0) for dy in (-3, -2) for dx in range(-4, 0)]                              # its deck house, aft
    points += [(dx, -1, lamp, 1.0) for dx in (-4, -1, 2, 5)]                                                           # lit ports
    points += [(-3 * direction, -2, lamp, 1.0), (-2 * direction, -5, deck, 1.0), (-2 * direction, -4, hull, 1.0), (6 * direction, -2, red, 1.0)]
    points += [(dx, dy, shine, a) for dx, dy, a in ((-4, 2, 0.6), (-3, 2, 0.4), (-1, 3, 0.45), (2, 2, 0.6), (3, 2, 0.4), (2, 4, 0.3), (5, 3, 0.4))]
    return [(int(round(x)) + dx, HORIZON + dy, colour, a * fade) for dx, dy, colour, a in points]


def fire_light(img: np.ndarray) -> None:
    """The warm air round the flame and the amber on the sand under it."""
    yy, xx = np.mgrid[0:H, 0:W]
    glow = np.exp(-(((xx - FIRE_X) / 44.0) ** 2 + ((yy - (FIRE_BASE - 32)) / 40.0) ** 2))
    img += glow[..., None] * np.array((34.0, 17.0, 0.0))
    pool = np.exp(-(((xx - FIRE_X) / 56.0) ** 2 + ((yy - FIRE_BASE) / 18.0) ** 2))
    img *= 1.0 - pool[..., None] * np.array((0.0, 0.06, 0.24))


@lru_cache(maxsize=1)
def still_sky() -> np.ndarray:
    return sky()


def background(n: int, r0: np.ndarray, sky_mask: np.ndarray) -> np.ndarray:
    """Sky, twinkling stars and the moving sea for frame n; sky_mask: where stars may show."""
    img = still_sky().copy()
    fx.stars(img, n, sky_mask)
    sea(img, n, r0)
    return img
