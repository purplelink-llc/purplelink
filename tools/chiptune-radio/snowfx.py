"""The moving things of the snowy-traveler scene on the 320x180 art grid: flame, embers, smoke, falling snow, stars.

Every function is a pure function of the frame number n and repeats exactly every FRAMES frames (whole cycles only), so the loop joins with
no crossfade. scenepack.py draws these into the baked loop; themes/snowy_traveler.py uses the same code for its code-drawn fallback.
Colours are sRGB floats 0..255.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

W, H = 320, 180
FPS = 15
FRAMES = 900                       # 60 s
SS = 4                             # supersampling of the flame
TAU = 2 * math.pi

FIRE_X, FIRE_BASE = 122.0, 142.0   # where the flame stands, art pixels
FLAME_H, FLAME_HW = 70.0, 29.0
FLAME_BANDS = ((0.05, (132, 30, 24)), (0.17, (206, 62, 20)), (0.33, (246, 118, 22)), (0.50, (255, 174, 40)), (0.68, (255, 220, 92)),
               (0.86, (255, 246, 196)))
EMBER_COLOURS = ((255, 236, 150), (255, 176, 52), (238, 100, 28), (168, 52, 28))


@lru_cache(maxsize=8)
def _lattice(seed: int, n: int = 64) -> np.ndarray:
    return np.random.default_rng(seed).random((n, n))


def noise(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    """Smooth value noise in 0..1 that repeats every 64 units in x and y."""
    t = _lattice(seed)
    xi, yi = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - xi, y - yi
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = t[yi % 64, xi % 64], t[yi % 64, (xi + 1) % 64]
    c, d = t[(yi + 1) % 64, xi % 64], t[(yi + 1) % 64, (xi + 1) % 64]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def _cycle(n: int, cycles: int, phase: float = 0.0) -> float:
    return math.sin(TAU * cycles * (n % FRAMES) / FRAMES + phase)


def flame(n: int, cx: float = FIRE_X, base: float = FIRE_BASE, height: float = FLAME_H, hw: float = FLAME_HW,
          half: bool = False) -> tuple:
    """(rgb [H,W,3], alpha [H,W]) of the flame at frame n: three tongues pushed about by rising noise, cut into flat colour bands.
    With half, every motion repeats in half the cycle (for a 30 s loop); the speeds are rounded to even so that it can."""
    odd = 1 if half else 0
    n = n % FRAMES
    x0, x1 = int(cx - hw - 12), int(cx + hw + 12)
    y0, y1 = int(base - height * 1.45), int(base + 5)
    xs = x0 + (np.arange((x1 - x0) * SS) + 0.5) / SS
    ys = y0 + (np.arange((y1 - y0) * SS) + 0.5) / SS
    X, Y = np.meshgrid(xs, ys)
    V = (base - Y) / height                                   # 0 at the base, 1 at the nominal tip
    scroll = n / FRAMES * 64.0                                # one noise period per loop, times a whole number below
    sway = noise(X / 14.0, Y / 18.0 + scroll * (3 + odd), 1) - 0.5
    fine = noise(X / 6.0, Y / 9.0 + scroll * 8, 2) - 0.5
    U = X + (sway * 11.0 + fine * 4.0) * np.clip(V, 0.0, 1.2)
    lick = noise(U / 5.5, Y / 15.0 + scroll * 4, 3) - 0.5       # tall narrow cells: tears between the tongues
    best = np.zeros_like(X)
    for dx, hs, ws, lean, cyc, ph in ((0.0, 1.02, 0.62, 1.0, 37, 0.0), (-12.0, 0.70, 0.42, -5.0, 47, 2.1), (11.0, 0.78, 0.40, 6.0, 41, 4.0),
                                      (-19.0, 0.40, 0.30, -5.0, 59, 1.0), (19.0, 0.46, 0.30, 5.0, 43, 5.0), (0.0, 0.46, 1.00, 0.0, 53, 3.0)):
        cyc += odd
        h = hs * (1.0 + 0.15 * _cycle(n, cyc, ph) + 0.09 * _cycle(n, cyc * 2 + 3 - odd, ph * 2))
        v = V / h
        u = np.clip(v, 0, 1)
        centre = cx + dx * (1 - 0.25 * u) + (lean + 3.5 * _cycle(n, cyc - 8, ph + 1)) * u ** 2 + 2.2 * np.sin(u * 6.0 - TAU * (n * (cyc + 20) % FRAMES) / FRAMES + ph) * u
        width = hw * ws * np.sqrt(np.clip((v + 0.12) / 0.32, 0, 1)) * np.clip(1 - v, 0, 1) ** 0.85
        with np.errstate(divide="ignore", invalid="ignore"):
            r = np.where(width > 0.3, np.abs(U - centre) / width, 9.0)
        heat = (1.0 - r) * (1.06 - 0.50 * u) + lick * (0.22 + 1.05 * u)
        best = np.maximum(best, np.where(r < 1.25, heat, 0.0))
    best = np.where(V < -0.04, 0.0, best)
    best *= 0.62 + 0.38 * np.clip((V + 0.04) / 0.22, 0, 1)     # the seat of the fire is redder, among the logs
    rgb = np.zeros(best.shape + (3,))
    for level, colour in FLAME_BANDS:
        rgb[best > level] = colour
    a = (best > FLAME_BANDS[0][0]).astype(np.float64)
    h, w = (y1 - y0), (x1 - x0)
    rgb = (rgb * a[..., None]).reshape(h, SS, w, SS, 3).mean((1, 3))
    a = a.reshape(h, SS, w, SS).mean((1, 3))
    full_rgb, full_a = np.zeros((H, W, 3)), np.zeros((H, W))
    ya, yb, xa, xb = max(0, y0), min(H, y1), max(0, x0), min(W, x1)
    full_a[ya:yb, xa:xb] = a[ya - y0:yb - y0, xa - x0:xb - x0]
    with np.errstate(divide="ignore", invalid="ignore"):
        col = np.where(a[..., None] > 0, rgb / np.maximum(a[..., None], 1e-9), 0.0)
    full_rgb[ya:yb, xa:xb] = col[ya - y0:yb - y0, xa - x0:xb - x0]
    return full_rgb, full_a


def _blend(img: np.ndarray, x: int, y: int, colour, a: float) -> None:
    if 0 <= x < W and 0 <= y < H:
        img[y, x] = img[y, x] * (1 - a) + np.asarray(colour, dtype=np.float64) * a


@lru_cache(maxsize=4)
def _embers(count: int, seed: int) -> tuple:
    r = np.random.default_rng(seed)
    life = r.choice([30, 36, 45, 50, 60, 75, 90, 100, 150], count)
    return (life, r.integers(0, FRAMES, count), r.normal(0, 8.0, count), r.uniform(45, 112, count), r.uniform(2, 9, count),
            r.uniform(0, TAU, count), r.uniform(-4, 14, count), r.random(count))


def embers(img: np.ndarray, n: int, cx: float = FIRE_X, base: float = FIRE_BASE, count: int = 70, seed: int = 21) -> None:
    life, off, x0, rise, wob, ph, drift, big = _embers(count, seed)
    for i in range(count):
        age = ((n + off[i]) % int(life[i])) / life[i]
        x = cx + x0[i] * (0.6 + age) + wob[i] * math.sin(ph[i] + age * 9) + drift[i] * age * age
        y = base - 20 - rise[i] * age ** 0.85
        c = EMBER_COLOURS[min(3, int(age * 4))]
        a = 1.0 if age < 0.75 else (1 - age) * 4
        xi, yi = int(round(x)), int(round(y))
        _blend(img, xi, yi, c, a)
        if big[i] < 0.22 and age < 0.6:
            _blend(img, xi, yi + 1, EMBER_COLOURS[min(3, int(age * 4) + 1)], a * 0.8)


def burst(img: np.ndarray, age: float, cx: float = FIRE_X, base: float = FIRE_BASE, seed: int = 5) -> None:
    """A shower of sparks when a stick goes on the fire; age 0..1."""
    r = np.random.default_rng(seed)
    for _ in range(55):
        ang, sp, lag = r.uniform(-1.15, 1.15), r.uniform(25, 80), r.uniform(0, 0.25)
        a = age - lag
        if not 0 <= a < 0.75:
            continue
        x = cx + math.sin(ang) * sp * a * 1.1 + 3 * math.sin(a * 14 + ang * 7)
        y = base - 18 - math.cos(ang) * sp * a * 1.5 + 22 * a * a
        _blend(img, int(round(x)), int(round(y)), EMBER_COLOURS[min(3, int(a * 5))], min(1.0, (0.75 - a) * 3))


def smoke(img: np.ndarray, n: int, cx: float = FIRE_X, base: float = FIRE_BASE) -> None:
    """Thin grey puffs that rise from above the flame, grow and drift right."""
    puffs, life = 12, 225
    yy, xx = np.mgrid[0:H, 0:W]
    density = np.zeros((H, W))
    for i in range(puffs):
        age = ((n + i * life / puffs) % life) / life
        px_, py = cx + 30 * age ** 1.6 + 4 * math.sin(age * 7 + i), base - 58 - 82 * age
        rad = 3.0 + 13.0 * age
        d2 = ((xx - px_) ** 2 + (yy - py) ** 2) / rad ** 2
        density += np.where(d2 < 1, (1 - d2), 0.0) * 0.24 * math.sin(math.pi * min(1.0, age * 1.15)) ** 1.2 * (1 - age * 0.5)
    lumps = noise(xx / 7.0, yy / 7.0 + (n % FRAMES) / FRAMES * 64 * 4, 9)
    a = np.clip(density * (0.6 + 0.8 * lumps), 0, 0.20)[..., None]
    img[:] = img * (1 - a) + np.array((96, 92, 130), dtype=np.float64) * a


SNOW = {  # layer: (flakes, whole screens fallen per loop, colour, alpha, two pixels, sway)
    "far": (230, 3, (122, 146, 204), 0.55, False, 1.5),
    "mid": (90, 5, (184, 202, 244), 0.80, False, 3.0),
    "near": (22, 8, (228, 238, 255), 0.90, True, 6.0),
}


@lru_cache(maxsize=4)
def _flakes(layer: str) -> tuple:
    count = SNOW[layer][0]
    r = np.random.default_rng({"far": 31, "mid": 32, "near": 33}[layer])
    return r.uniform(0, W, count), r.uniform(0, H + 8, count), r.uniform(0, TAU, count), r.integers(4, 10, count), r.integers(-1, 2, count)


def snow(img: np.ndarray, n: int, layer: str) -> None:
    count, falls, colour, alpha, big, sway = SNOW[layer]
    x0, y0, ph, cyc, slant = _flakes(layer)
    u = (n % FRAMES) / FRAMES
    for i in range(count):
        y = (y0[i] + u * falls * (H + 8)) % (H + 8) - 4
        x = (x0[i] + sway * math.sin(TAU * cyc[i] * u + ph[i]) + slant[i] * u * W) % W
        xi, yi = int(x), int(y)
        _blend(img, xi, yi, colour, alpha)
        if big:
            _blend(img, xi + 1, yi, colour, alpha * 0.75)
            _blend(img, xi, yi + 1, colour, alpha * 0.75)
            _blend(img, xi + 1, yi + 1, colour, alpha * 0.45)


@lru_cache(maxsize=1)
def _stars() -> tuple:
    r = np.random.default_rng(41)
    c = 60
    return r.integers(0, W, c), (r.random(c) ** 1.4 * 72).astype(int), r.integers(4, 16, c), r.uniform(0, TAU, c), r.random(c)


def stars(img: np.ndarray, n: int, sky: np.ndarray) -> None:
    xs, ys, cyc, ph, big = _stars()
    for x, y, c, p, b in zip(xs, ys, cyc, ph, big):
        if sky[y, x]:
            tw = 0.55 + 0.45 * _cycle(n, int(c), p)
            _blend(img, int(x), int(y), (222, 232, 255), 0.2 + 0.6 * tw * (0.35 + 0.65 * b))


def sky_gradient() -> np.ndarray:
    stops = ((0, (9, 12, 34)), (30, (16, 26, 62)), (55, (32, 52, 100)), (75, (62, 86, 140)), (180, (62, 86, 140)))
    rows = np.arange(H) + 0.5
    g = np.stack([np.interp(rows, [s[0] for s in stops], [s[1][k] for s in stops]) for k in range(3)], -1)
    return np.repeat(g[:, None, :], W, axis=1)


def moon(img: np.ndarray, cx: int = 101, cy: int = 21, r: float = 7.5) -> None:
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.hypot(xx - cx, yy - cy)
    halo = (np.clip(1 - d / 30.0, 0, 1) ** 2 * 0.30)[..., None]
    img[:] = img * (1 - halo) + np.array((120, 150, 220), dtype=np.float64) * halo
    disc = (d <= r) & (np.hypot(xx - cx - 3.6, yy - cy + 2.4) > r - 0.6)
    img[disc] = (236, 238, 226)
