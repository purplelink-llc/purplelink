"""Blender scene for the rainy-forest stills: a travelling musician resting under a rock overhang beside a large fire, a fox asleep near by,
a lute against the pack, dark wet pines past the edge of the rock.

    Blender -b --factory-startup --python blender/rain_musician.py -- --out DIR --comp a|b [--samples 32]

Stills only for now: `env` (rock, forest, ground, characters), `front` (the fire stones and the logs that cross the flame) and `depth`.
rainpack.py adds the flame, the rain, the mist and the palette. Coordinates and helpers are snowy_traveler.py's: art pixels (320x180) plus a
distance in metres.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys

import bpy
import numpy as np
from mathutils import Vector, noise as bnoise

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snowy_traveler as st  # noqa: E402
from snowy_traveler import F, HORIZON, blob, coll, mat, mesh, pine, px, tube, world  # noqa: E402

M = st.M
CAM_H = st.CAM_H


def ground_row(d: float) -> float:
    return HORIZON + CAM_H * F / d


# Per composition: where the fire is, the outline of the opening in the rock (art px; rock is everything outside it), the lip the rain drips
# from, the musician (hip column, distance, facing: +1 towards the right), the fox and the lute.
COMPS = {
    "a": dict(
        fire=(186.0, 9.0), flame=(98.0, 39.0),
        opening=[(148, 186), (149, 128), (153, 92), (163, 66), (182, 48), (210, 37), (245, 31), (285, 34), (340, 26), (340, 186)],
        who=(76.0, 8.2, 1), pose="recline", fox=(264.0, 8.0, -1), lute=(16.0, 8.1),
        trees=[(186, 17, 88), (214, 24, 66), (252, 15, 126), (276, 30, 52), (304, 13.5, 160), (234, 42, 36), (322, 20, 96), (166, 34, 44)],
    ),
    "b": dict(
        fire=(128.0, 8.6), flame=(108.0, 45.0),
        opening=[(-20, 186), (-20, 62), (12, 42), (48, 28), (96, 20), (142, 25), (176, 40), (194, 66), (201, 98), (200, 132), (202, 186)],
        who=(252.0, 8.0, -1), pose="sit", fox=(50.0, 7.8, 1), lute=(307.0, 8.0),
        trees=[(10, 13.5, 160), (38, 22, 84), (66, 34, 46), (96, 46, 34), (150, 26, 62), (178, 16, 108), (24, 40, 40), (122, 52, 30)],
    ),
}


SIZE = 1.16                                       # the musician and lute, so he reads at thumbnail size


def materials() -> None:
    M.update(
        rock=mat("rock", (92, 82, 84), 0.95, mottle=0.34, scale=2.6),
        rockdark=mat("rockdark", (58, 54, 62), 0.95, mottle=0.3, scale=3.5),
        moss=mat("moss", (58, 82, 50), 1.0, mottle=0.4, scale=14),
        earth=mat("earth", (70, 54, 42), 0.95, mottle=0.3, scale=3),
        pebble=mat("pebble", (96, 88, 82), 0.8, mottle=0.3, scale=20),
        fern=mat("fern", (44, 96, 66), 0.9),
        needle=mat("needle", (22, 58, 52), 0.9, mottle=0.3, scale=9),
        needle_lit=mat("needle_lit", (38, 84, 70), 0.6, mottle=0.25, scale=9),
        needle_far=mat("needle_far", (30, 66, 68), 1.0),
        trunk=mat("trunk", (46, 34, 30), 0.95),
        stone=mat("stone", (112, 102, 100), 0.9, mottle=0.3, scale=14),
        char=mat("char", (44, 26, 20), 0.9, emit=(255, 90, 20), strength=0.5),
        frontlog=mat("frontlog", (38, 24, 18), 1.0, emit=(255, 82, 16), strength=0.06, mottle=0.5, scale=25),
        cut=mat("cut", (170, 122, 78), 0.9, mottle=0.25, scale=30),
        ember=mat("ember", (80, 30, 10), 0.9, emit=(255, 110, 20), strength=5.0, mottle=0.6, scale=18),
        coat=mat("coat", (116, 62, 140), 0.85, mottle=0.1, scale=12, emit=(62, 30, 84), strength=0.14),
        coatshade=mat("coatshade", (76, 40, 98), 0.9),
        cream=mat("cream", (232, 214, 176), 0.9, emit=(150, 130, 96), strength=0.16),
        skin=mat("skin", (196, 130, 100), 0.9, emit=(120, 70, 46), strength=0.12),
        hair=mat("hair", (52, 32, 26), 0.9),
        hat=mat("hat", (150, 108, 66), 0.85, mottle=0.14, scale=20),
        hatband=mat("hatband", (44, 92, 100), 0.9),
        trouser=mat("trouser", (76, 72, 58), 0.9, mottle=0.1, scale=16),
        boot=mat("boot", (64, 40, 28), 0.7),
        dark=mat("dark", (16, 11, 13), 0.7),
        pack=mat("pack", (150, 98, 56), 0.9, mottle=0.1, scale=14, emit=(92, 54, 28), strength=0.12),
        strap=mat("strap", (66, 34, 24), 0.8),
        roll=mat("roll", (60, 92, 118), 0.9, mottle=0.14, scale=18),
        blanket=mat("blanket", (54, 68, 96), 0.95, mottle=0.14, scale=22),
        fox=mat("fox", (208, 84, 30), 0.95, mottle=0.14, scale=28, emit=(120, 42, 10), strength=0.14),
        foxwhite=mat("foxwhite", (238, 232, 218), 0.95, emit=(130, 124, 112), strength=0.14),
        foxblack=mat("foxblack", (30, 18, 18), 0.95),
        brush=mat("brush", (224, 108, 36), 0.95, mottle=0.1, scale=28, emit=(170, 66, 14), strength=0.24),
        lute=mat("lute", (206, 138, 66), 0.45, mottle=0.08, scale=30, emit=(110, 66, 24), strength=0.14),
        luterim=mat("luterim", (104, 56, 30), 0.6),
        neck=mat("neck", (86, 52, 34), 0.7),
    )


# ------------------------------------------------------------------------------------------------ rock, forest, ground, fire
def inside(poly, c: float, r: float) -> bool:
    hit = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > r) != (y1 > r) and c < x0 + (r - y0) / (y1 - y0) * (x1 - x0):
            hit = not hit
    return hit


def rock_d(c: float, r: float) -> float:
    """Distance of the rock face: the back wall near the floor, coming forward overhead into a ceiling."""
    up = min(1.0, max(0.0, (78.0 - r) / 90.0))
    warp = r + 9.0 * bnoise.noise(Vector((c * 0.018, r * 0.01, 2.0)))
    beds = bnoise.noise(Vector((c * 0.012, warp * 0.075, 0.7)))                     # long flat beds of stone, stepped in and out
    bump = round(beds * 4.0) / 4.0 * 0.95 + bnoise.noise(Vector((c * 0.035, warp * 0.05, 4.0))) * 0.50
    return 11.2 - 2.6 * up + bump


def build_rock(comp: dict) -> None:
    poly = comp["opening"]
    step = 4.0
    cols, rows = np.arange(-36, 361, step), np.arange(-30, 175, step)
    rng = random.Random(5)
    verts, faces, index = [], [], []
    for r in rows:
        for c in cols:
            jc, jr = c + rng.uniform(-1.2, 1.2), r + rng.uniform(-1.2, 1.2)
            d = rock_d(jc, jr) + rng.uniform(-0.03, 0.03)
            verts.append(world(jc, jr, d))
    n = len(cols)
    for j in range(len(rows) - 1):
        for i in range(n - 1):
            a = j * n + i
            for tri, (c, r) in (((a, a + 1, a + n), (cols[i] + 1.3, rows[j] + 1.3)), ((a + 1, a + n + 1, a + n), (cols[i] + 2.7, rows[j] + 2.7))):
                if not inside(poly, c, r):
                    faces.append(tri)
                    index.append(1 if bnoise.noise(Vector((c * 0.010, r * 0.06, 9.0))) > 0.18 else 0)
    mesh("rock", verts, faces, M["rock"], "static", smooth=False, mats=[M["rock"], M["rockdark"]], index=index)
    k = 0
    for (x0, y0), (x1, y1) in zip(poly, poly[1:]):                      # boulders along the edge, so the outline is broken stone
        length = math.hypot(x1 - x0, y1 - y0)
        for s in range(max(1, int(length / 8))):
            t = (s + rng.random() * 0.5) / max(1, int(length / 8))
            c, r = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            if r > 175 or c < -30 or c > 335:
                continue
            nx, ny = -(y1 - y0) / length, (x1 - x0) / length
            if inside(poly, c + nx * 6, r + ny * 6):
                nx, ny = -nx, -ny
            size = rng.uniform(5.5, 10.5)
            d = rock_d(c, r) - 0.25
            at = (c + nx * size * 0.55, r + ny * size * 0.55)
            blob(f"lip{k}", world(*at, d), px(size * 1.15, d), px(size, d), px(size * 0.85, d), M["rock" if k % 3 else "rockdark"], "static",
                 sub=2, jitter=0.75, seed=200 + k)
            if ny < -0.3 and k % 2 == 0:                                 # hanging moss under the overhang
                for h in range(3):
                    mc = c + rng.uniform(-5, 5)
                    tube(f"hang{k}_{h}", [world(mc, r - 1, d - 0.35), world(mc + rng.uniform(-1.5, 1.5), r + rng.uniform(4, 11), d - 0.35)],
                         [px(1.1, d), px(0.25, d)], M["moss"], "static", sides=5)
            k += 1
    for i in range(34):                                                  # ledges on the wall
        c, r = rng.uniform(-10, 330), rng.uniform(8, 130)
        if any(inside(poly, c + dc, r) for dc in (-20, 0, 20)):
            continue
        d = rock_d(c, r)
        blob(f"ledge{i}", world(c, r, d + 0.05), px(rng.uniform(12, 30), d), px(5, d), px(rng.uniform(2.0, 4), d), M["rock" if i % 2 else "rockdark"],
             "static", sub=2, jitter=0.35, seed=400 + i)


def build_forest(comp: dict) -> None:
    for i, (col, d, h) in enumerate(comp["trees"]):
        pine(f"mid{i}", col, d, h, h * 0.44, "static", 40 + i, needle=M["needle"], cap=M["needle_lit"], tiers=9 if h > 90 else 6)
    rng = random.Random(12)
    for i in range(170):
        d = rng.uniform(34, 90)
        col = rng.uniform(-30, 350)
        h = rng.uniform(26, 58) * 34 / d
        pine(f"far{i}", col, d, h, h * 0.42, "static", 100 + i, needle=M["needle_far"], cap=M["needle_far"], tiers=4)


def build_ground(comp: dict) -> None:
    fc, fd = comp["fire"]
    fire = world(fc, ground_row(fd), fd)
    xs = np.concatenate([np.linspace(-60, -9, 30), np.linspace(-8, 8, 150), np.linspace(9, 60, 30)])
    ys = np.concatenate([np.linspace(3, 14, 120), np.linspace(14.3, 40, 60), np.linspace(42, 200, 40)])
    verts = []
    for y in ys:
        for x in xs:
            far = min(1.0, max(0.0, (math.hypot(x - fire.x, y - fd) - 2.0) / 4.0))
            z = far * 0.10 * bnoise.noise(Vector((x * 0.6, y * 0.6, 3.0))) + 0.012 * bnoise.noise(Vector((x * 4.0, y * 4.0, 1.0)))
            verts.append((x, y, z))
    nx = len(xs)
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(len(ys) - 1) for i in range(nx - 1)]
    mesh("ground", verts, faces, M["earth"], "static")
    rng = random.Random(4)
    for i in range(150):
        d, col, r = rng.uniform(6.2, 13.0), rng.uniform(2, 318), rng.uniform(0.6, 2.0)
        if abs(col - fc) < 46 and abs(d - fd) < 1.3:
            continue
        blob(f"peb{i}", world(col, ground_row(d), d), px(r * 1.4, d), px(r, d), px(r * 0.7, d), M["pebble"], "static", sub=1, jitter=0.4, seed=i)
    lo, hi = (160, 316) if comp["pose"] == "recline" else (2, 186)        # ferns out in the wet, past the lip
    for i in range(34):
        d, col = rng.uniform(11.6, 15.0), rng.uniform(lo, hi)
        base = world(col, ground_row(d) + 1, d)
        for j in range(7):
            a = math.radians(-80 + j * 26 + rng.uniform(-8, 8))
            long = rng.uniform(8, 16)
            tip = world(col + math.sin(a) * long, ground_row(d) - math.cos(a) * long * 0.8, d - 0.1)
            mid = base.lerp(tip, 0.55) + Vector((0, 0, px(3.5, d)))
            tube(f"fern{i}_{j}", [base, mid, tip], [px(1.0, d), px(1.6, d), px(0.2, d)], M["fern"], "static", sides=4)


def build_fire(comp: dict) -> None:
    fc, fd = comp["fire"]
    s = comp["flame"][1] / 37.0
    base = ground_row(fd)
    fire = world(fc, base, fd)
    rng = random.Random(9)
    for k in range(13):
        a = 2 * math.pi * (k + 0.35) / 13
        c = fire + Vector((math.cos(a) * px(35 * s, fd), math.sin(a) * 0.52, 0.04))
        blob(f"stone{k}", c, px(rng.uniform(6.0, 8.6) * s, fd), 0.12, rng.uniform(0.08, 0.115), M["stone"],
             "front" if math.sin(a) < -0.2 else "static", sub=2, jitter=0.45, seed=60 + k)
    P = lambda c, r, dy=0.0: world(fc + c * s, base + r * s, fd + dy)
    for k, (c0, r0, dy0, c1, r1, dy1) in enumerate(((-33, 1, -0.20, 14, -30, 0.08), (33, 2, -0.12, -12, -34, 0.12), (-20, -6, 0.30, 20, -2, -0.22),
                                                    (26, -7, 0.28, -24, 0, -0.20), (1, 2, -0.36, 3, -30, 0.14))):
        a, b = P(c0, r0, dy0), P(c1, r1, dy1)
        tube(f"firelog{k}", [a, a.lerp(b, 0.5), b], [0.082, 0.072, 0.052], M["char"], "static", sides=9, smooth=False)
    for k, (c0, r0, c1, r1) in enumerate(((-31, 4, 9, -12), (31, 3, -10, -10))):
        a, b = P(c0, r0, -0.42 - 0.03 * k), P(c1, r1, -0.30)
        tube(f"frontlog{k}", [a, a.lerp(b, 0.5), b], [0.095, 0.082, 0.06], M["frontlog"], "front", sides=10, smooth=False)
        tube(f"frontend{k}", [a, a + (a - b).normalized() * 0.014], [0.07] * 2, M["cut"], "front", sides=10, smooth=False)
    blob("coals", fire + Vector((0, 0, 0.02)), px(27 * s, fd), 0.36, 0.075, M["ember"], "static", sub=3, jitter=0.4, seed=5)


# ------------------------------------------------------------------------------------------------ musician, lute, fox
def build_musician(comp: dict) -> None:
    hip_col, d, s = comp["who"]
    g = "who"
    base = ground_row(d)
    P = lambda x, y, dy=0.0: world(hip_col + s * x * SIZE, base - y * SIZE, d + dy)   # x: art px towards the fire, y: up from the ground
    R = lambda n: px(n * SIZE, d)
    sit = comp["pose"] == "sit"
    if sit:
        chest, neck, head = (-6, 33), (-7, 43), (-5, 54)
        legs = (((22, 32), (33, 4), 0.20), ((17, 35), (25, 4), -0.20))
        near = ((-5, 38), (3, 20), (19, 34))                                 # shoulder, elbow, hand: clasped on the near knee
        far = ((-4, 39), (9, 23), (21, 31))
    else:
        chest, neck, head = (-17, 30), (-24, 39), (-25, 50)
        legs = (((27, 9), (52, 4), 0.20), ((24, 33), (37, 4), -0.20))
        near = ((-18, 33), (-7, 14), (5, 18))                                # hand resting on the belly
        far = ((-17, 35), (3, 27), (23, 33))                                 # hand hanging over the raised knee
    pc, pr = ((-22, 17) if sit else (-37, 18))
    blob("pack", P(pc, pr, 0.30), R(16), R(11), R(19), M["pack"], g, sub=3, jitter=0.16, seed=3)
    blob("flap", P(pc + 1, pr + 9, 0.12), R(13), R(9), R(7), M["pack"], g, sub=3, jitter=0.1, seed=8)
    for k, x in enumerate((-7, 6)):                                       # straps and buckles, so it reads as a pack and not a boulder
        tube(f"strap{k}", [P(pc + x, pr + 15, 0.0), P(pc + x, pr + 6, -0.10), P(pc + x, pr - 4, -0.10), P(pc + x, pr - 15, 0.04)], [R(1.7)] * 4,
             M["strap"], g, sides=8)
        blob(f"buckle{k}", P(pc + x, pr - 1, -0.17), R(2.1), R(1.6), R(2.1), M["cream"], g, sub=2)
    tube("roll", [P(pc - 13, pr + 20, 0.22), P(pc + 11, pr + 21, 0.18)], [R(6)] * 2, M["roll"], g, sides=12)
    for k, (knee, foot, dy) in enumerate(legs):
        tube(f"leg{k}", [P(0, 9, dy), P(knee[0] / 2, (9 + knee[1]) / 2 + (1 if sit or k else 0), dy), P(*knee, dy),
                         P((knee[0] + foot[0]) / 2, (knee[1] + foot[1]) / 2, dy), P(foot[0], foot[1] + 2, dy)],
             [R(8.6), R(7.6), R(6.4), R(5.2), R(4.6)], M["trouser"], g)
        tube(f"boot{k}", [P(foot[0] - 1, foot[1] + 8, dy), P(foot[0], foot[1], dy), P(foot[0] + 9, foot[1] - 1, dy - 0.04)],
             [R(5.4), R(5.8), R(3.8)], M["boot"], g)
    mid = (chest[0] * 0.45, 9 + (chest[1] - 9) * 0.45)
    tube("torso", [P(1, 10), P(*mid), P(*chest), P(*neck)], [R(11), R(11), R(12), R(6)], M["coat"], g, sides=24)
    tube("skirt", [P(-3, 13, 0.05), P(3, 9, -0.02), P(8, 7, -0.04)], [R(10), R(7.5), R(3.5)], M["coatshade"], g, sides=20, fold=0.14, folds=7)
    tube("belt", [P(0, 12, -0.02), P(-2, 16, -0.02)], [R(11.4)] * 2, M["boot"], g, sides=24)
    tube("placket", [P(chest[0] + 9, chest[1] + 4, -0.26), P(mid[0] + 9, mid[1] + 4, -0.34), P(5, 15, -0.34)], [R(1.1)] * 3, M["cream"], g, sides=6)
    tube("scarf", [P(neck[0] - 5, neck[1] - 1, -0.05), P(neck[0] + 2, neck[1] - 3, -0.22), P(neck[0] + 8, neck[1], -0.05)], [R(3.0), R(3.8), R(2.6)],
         M["hatband"], g)
    for name, (sh, el, hand), dy, m in (("far", far, 0.02 if sit else -0.34, "coatshade"), ("near", near, -0.40, "coat")):
        tube(f"arm{name}", [P(*sh, dy * 0.6), P(*el, dy), P(*hand, dy)], [R(6.2), R(5.0), R(3.8)], M[m], g)
        dx, dz = hand[0] - el[0], hand[1] - el[1]
        n = math.hypot(dx, dz)
        ux, uz = dx / n, dz / n
        tube(f"cuff{name}", [P(hand[0] - ux * 3.5, hand[1] - uz * 3.5, dy), P(hand[0] - ux, hand[1] - uz, dy)], [R(4.6)] * 2, M["cream"], g, smooth=False)
        blob(f"hand{name}", P(hand[0] + ux * 2.2, hand[1] + uz * 2.2, dy - 0.02), R(3.6), R(3.4), R(3.2), M["skin"], g)
        tube(f"thumb{name}", [P(hand[0] + ux * 2, hand[1] + uz * 2 + 2, dy - 0.04), P(hand[0] + ux * 5.5, hand[1] + uz * 5.5 + 2.4, dy - 0.04)],
             [R(1.5), R(1.0)], M["skin"], g, sides=6)
    hx, hy = head
    blob("head", P(hx, hy, -0.05), R(9), R(8.6), R(9.6), M["skin"], g)
    blob("hairback", P(hx - 4.5, hy - 1, 0.02), R(7.6), R(8.8), R(9.6), M["hair"], g)
    tube("tail", [P(hx - 8, hy - 3, 0.0), P(hx - 12, hy - 9, -0.02), P(hx - 11, hy - 15, -0.04)], [R(4.0), R(3.0), R(1.0)], M["hair"], g)
    blob("nose", P(hx + 8.6, hy - 1.5, -0.22), R(2.0), R(1.8), R(1.8), M["skin"], g, sub=2)
    tube("eye", [P(hx + 4.0, hy - 0.4, -0.45), P(hx + 6.8, hy - 1.0, -0.45)], [R(0.8)] * 2, M["dark"], g, sides=6)     # closed, resting
    tube("mouth", [P(hx + 4.6, hy - 5.6, -0.42), P(hx + 6.4, hy - 5.2, -0.42)], [R(0.6)] * 2, M["dark"], g, sides=6)
    # the wide hat, tipped a little over the eyes, with a long pale feather: the silhouette that is his
    tip = 0.22 if sit else 0.06
    ring = lambda x, r, rise: [P(hx + x, hy + rise, -0.05), P(hx + x, hy + rise + 1.6, -0.05)]
    tube("brim", [P(hx - 16, hy + 7 + 16 * tip, -0.05), P(hx, hy + 7.5, -0.30), P(hx + 16, hy + 7 - 16 * tip, -0.05)], [R(1.6), R(3.0), R(1.6)],
         M["hat"], g, sides=16)
    tube("crown", [P(hx - 1, hy + 8, -0.06), P(hx - 2.0, hy + 15, -0.04), P(hx - 3.5, hy + 19, -0.02)], [R(9.4), R(8.0), R(5.0)], M["hat"], g, sides=20)
    tube("hatband", [P(hx - 1.1, hy + 9, -0.08), P(hx - 1.4, hy + 11.6, -0.07)], [R(9.8)] * 2, M["hatband"], g, sides=20, smooth=False)
    tube("feather", [P(hx - 6, hy + 11, -0.55), P(hx - 14, hy + 20, -0.55), P(hx - 24, hy + 25, -0.55), P(hx - 32, hy + 25, -0.55)],
         [R(0.7), R(3.0), R(2.6), R(0.3)], M["cream"], g, sides=8, depth=0.3)


def build_lute(comp: dict) -> None:
    """A lute stood on the ground, its neck leaning in to rest against the pack."""
    col, d = comp["lute"]
    s = comp["who"][2]
    base = ground_row(d)
    P = lambda x, y, dy=0.0: world(col + s * x * SIZE, base - y * SIZE, d + dy)    # x: towards the pack's owner
    R = lambda n: px(n * SIZE, d)
    g = "who"
    lean = math.radians(20)
    ax, ay = math.sin(lean), math.cos(lean)
    A = lambda u, side=0.0, dy=0.0: P(u * ax + side * ay, u * ay - side * ax, dy)   # u: up the lute's length
    tube("bowl", [A(1, 0, 0.02), A(6, 0, 0), A(13, 0), A(20, 0), A(26, 0), A(30, 0)], [R(4), R(10.5), R(13), R(11), R(6.5), R(3.2)], M["luterim"], g,
         sides=24, depth=0.5)
    tube("face", [A(3, 0, -0.14), A(7, 0, -0.16), A(13, 0, -0.17), A(19, 0, -0.16), A(25, 0, -0.14), A(28, 0, -0.13)],
         [R(3.4), R(8.8), R(11), R(9.2), R(5.0), R(2.0)], M["lute"], g, sides=24, depth=0.25)
    tube("hole", [A(17.5, 0, -0.22), A(17.5, 0, -0.245)], [R(3.6)] * 2, M["dark"], g, sides=16, smooth=False)
    tube("bridge", [A(8, -4.5, -0.23), A(8, 4.5, -0.23)], [R(1.1)] * 2, M["neck"], g, sides=6)
    tube("neck", [A(27, 0, -0.12), A(52, 0, -0.10)], [R(2.6), R(2.3)], M["neck"], g, sides=10)
    tube("pegbox", [A(51, 0, -0.10), A(58, -6, -0.08)], [R(2.6), R(1.8)], M["neck"], g, sides=8)          # bent back, as a lute's is
    for k, u in enumerate((53.5, 56.5)):
        tube(f"peg{k}", [A(u, -6.5, -0.12), A(u, 1.5, -0.12)], [R(1.0)] * 2, M["cream"], g, sides=6)


def build_fox(comp: dict) -> None:
    """A fox curled on a folded blanket: big upright ears, white cheeks, black socks, a white-tipped brush wrapped round its nose side."""
    col, d, s = comp["fox"]
    g = "who"
    base = ground_row(d)
    P = lambda x, y, dy=0.0: world(col + s * x, base - y, d + dy)            # x: towards the fire
    R = lambda n: px(n, d)
    tube("mat", [P(-27, 1.0, 0.1), P(0, 1.6, 0.05), P(26, 1.0, 0.0)], [R(3.4), R(3.8), R(3.2)], M["blanket"], g, sides=16, depth=3.0)
    blob("body", P(-6, 13), R(19), R(13), R(11.5), M["fox"], g, sub=4)
    blob("haunch", P(-16, 11.5, -0.10), R(11), R(11), R(10), M["fox"], g)
    hx, hy = 12.0, 15.0
    blob("head", P(hx, hy, -0.32), R(9.4), R(8.4), R(8.0), M["fox"], g, sub=4)
    for side in (-1, 1):
        blob(f"cheek{side}", P(hx + side * 4.4 + 1, hy - 3.2, -0.42), R(5.0), R(3.6), R(3.6), M["foxwhite"], g)
        base_x = hx + side * 5.4
        tube(f"ear{side}", [P(base_x, hy + 4, -0.34), P(base_x + side * 2.0, hy + 11, -0.36), P(base_x + side * 3.6, hy + 18, -0.36)],
             [R(4.6), R(2.8), R(0.2)], M["fox"], g, sides=8, depth=0.5)
        tube(f"inner{side}", [P(base_x + side * 0.4, hy + 5.5, -0.46), P(base_x + side * 1.9, hy + 11, -0.47)], [R(2.2), R(0.6)], M["foxwhite"], g,
             sides=6, depth=0.3)
        tube(f"eartip{side}", [P(base_x + side * 2.7, hy + 14, -0.40), P(base_x + side * 3.7, hy + 18.6, -0.40)], [R(1.9), R(0.2)], M["foxblack"], g,
             sides=8, depth=0.5)
        tube(f"eye{side}", [P(hx + side * 6.0 + 1, hy + 0.8, -0.62), P(hx + side * 3.6 + 1, hy - 0.2, -0.63), P(hx + side * 1.8 + 1, hy + 0.4, -0.63)],
             [R(0.7)] * 3, M["foxblack"], g, sides=6)
    tube("muzzle", [P(hx + 1, hy - 2.2, -0.45), P(hx + 2.6, hy - 5.6, -0.66)], [R(4.0), R(2.0)], M["foxwhite"], g)
    blob("nose", P(hx + 2.9, hy - 5.6, -0.73), R(1.7), R(1.6), R(1.5), M["foxblack"], g, sub=2)
    for k, x in enumerate((19.0, 26.0)):
        blob(f"paw{k}", P(x, 4.6 - k * 0.4, -0.45 + k * 0.05), R(3.8), R(3.0), R(2.4), M["foxblack"], g, sub=2)
    tube("brush", [P(-24, 14, -0.10), P(-28, 7, -0.40), P(-23, 3.8, -0.70), P(-15, 3.8, -0.86), P(-8, 4.0, -0.90)], [R(3.6), R(6.0), R(6.6), R(6.2), R(5.6)],
         M["brush"], g, sides=18)
    tube("brushtip", [P(-10, 4.0, -0.91), P(-4, 4.2, -0.92), P(3, 5.0, -0.92)], [R(5.8), R(4.4), R(0.7)], M["foxwhite"], g, sides=18)


# ------------------------------------------------------------------------------------------------ lights
def lights(comp: dict) -> None:
    def light(name, kind, loc, colour, energy, radius=None, rot=None, only=None):
        la = bpy.data.lights.new(name, kind)
        la.color, la.energy = colour, energy
        if radius is not None:
            la.shadow_soft_size = radius
        ob = bpy.data.objects.new(name, la)
        ob.location = loc
        if rot:
            ob.rotation_euler = rot
        bpy.context.scene.collection.objects.link(ob)
        if only is not None:
            c = bpy.data.collections.new(name + "_receivers")
            for o in only:
                c.objects.link(o)
            ob.light_linking.receiver_collection = c

    fc, fd = comp["fire"]
    fire = world(fc, ground_row(fd), fd)
    light("fire", "POINT", fire + Vector((0, -0.05, 0.60)), (1.0, 0.42, 0.09), 225.0, 0.30)
    light("fire_high", "POINT", fire + Vector((0, -0.30, 1.30)), (1.0, 0.50, 0.14), 110.0, 0.45)
    light("fire_front", "POINT", fire + Vector((0.3 * comp["who"][2], -1.0, 0.8)), (1.0, 0.56, 0.22), 26.0, 0.35)
    light("sky", "SUN", (0, 0, 20), (0.30, 0.66, 0.72), 0.75, rot=(math.radians(46), math.radians(34), 0))
    light("rim", "SUN", (0, 0, 20), (0.32, 0.80, 0.82), 1.1, rot=(math.radians(-55), math.radians(-30), 0))
    hc, hd, hs = comp["who"]
    xc, xd, xs = comp["fox"]
    people = list(coll("who").objects)
    light("fill", "POINT", world(hc + hs * 46, ground_row(hd) - 62, hd - 1.4), (1.0, 0.68, 0.42), 58.0, 0.7, only=people)
    light("fill_fox", "POINT", world(xc + xs * 24, ground_row(xd) - 40, xd - 1.2), (1.0, 0.70, 0.46), 12.0, 0.6, only=people)
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = st.lin((34, 92, 100))
    bg.inputs["Strength"].default_value = 0.70


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--comp", choices=sorted(COMPS), required=True)
    ap.add_argument("--samples", type=int, default=32)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    comp = COMPS[a.comp]
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials()
    for g in ("static", "front", "who"):
        coll(g)
    build_ground(comp)
    build_rock(comp)
    build_forest(comp)
    build_fire(comp)
    build_musician(comp)
    build_lute(comp)
    build_fox(comp)
    lights(comp)
    st.camera(a.samples)
    tmp = os.path.join(a.out, "_pass.exr")

    def save(name: str, rgba: np.ndarray) -> None:
        np.savez_compressed(os.path.join(a.out, name + ".npz"), rgba=rgba.astype(np.float16))
        print(f"DONE {name}", flush=True)

    st.show("static", "who")
    save("env", st.render(tmp))
    st.show("front")
    save("front", st.render(tmp))
    st.show("static", "who")
    bpy.context.view_layer.material_override = st.depth_material()
    z = st.render(tmp)
    np.savez_compressed(os.path.join(a.out, "depth.npz"), z=np.where(z[..., 3] > 0.5, z[..., 0], np.inf).astype(np.float32))
    print("DONE depth", flush=True)
    os.remove(tmp)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
