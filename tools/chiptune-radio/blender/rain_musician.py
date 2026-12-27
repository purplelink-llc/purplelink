"""Blender scene for the rainy-forest stills: a travelling musician resting under a rock overhang beside a large fire, a fox asleep near by,
a lute against the pack, dark wet pines past the edge of the rock.

    Blender -b --factory-startup --python blender/rain_musician.py -- --out DIR [--samples 32]

Stills only for now: `env` (rock, forest, ground, characters), `front` (the fire stones and the logs that cross the flame) and `depth`.
rainpack.py adds the flame, the rain, the mist and the palette. Coordinates and helpers are snowy_traveler.py's: art pixels (320x180) plus a
distance in metres.
"""
from __future__ import annotations

import argparse
import time
import math
import os
import random
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise as bnoise

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))     # for rainpose.py
import rainpose  # noqa: E402
import snowy_traveler as st  # noqa: E402
from snowy_traveler import F, HORIZON, blob, coll, mat, mesh, pine, px, tube, world  # noqa: E402

M = st.M
CAM_H = st.CAM_H


def ground_row(d: float) -> float:
    return HORIZON + CAM_H * F / d


# Where the fire is, the outline of the opening in the rock (art px; rock is everything outside it), the musician (hip column, distance,
# facing: +1 towards the right), the fox, the lute and the pines.
COMP = dict(
    fire=(128.0, 8.6), flame=(108.0, 45.0),
    opening=[(-20, 186), (-20, 30), (16, 16), (60, 7), (120, 4), (168, 14), (198, 36), (213, 68), (218, 108), (214, 186)],
    who=(238.0, 8.0, -1), lean=17.0, fox=(44.0, 7.8, 1), lute=(303.0, 7.8),
    trees=[(10, 13.5, 160), (38, 22, 84), (66, 34, 46), (96, 46, 34), (150, 26, 66), (180, 16, 112), (210, 21, 84), (24, 40, 40), (122, 52, 30)],
)


SIZE = 1.43                                       # the musician and the pack, so they hold up at thumbnail size beside scenes 1 and 2
LUTE_SIZE = 1.3
HEAD = 10.0                                       # head radius, art px before SIZE
FACE = ("head", "nose")                           # left out of the cool rim light
HAND = 0.70                                       # the hand on the mug, against the size it was first drawn
YAW = math.radians(55)                            # the head turned from profile towards the viewer


def materials() -> None:
    M.update(
        rock=mat("rock", (60, 72, 82), 0.95, mottle=0.16, scale=2.0),
        rockdark=mat("rockdark", (46, 58, 70), 0.95, mottle=0.14, scale=2.5),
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
        coat=mat("coat", (176, 86, 184), 0.85, mottle=0.08, scale=12, emit=(104, 40, 110), strength=0.18),
        coatshade=mat("coatshade", (112, 52, 132), 0.9, emit=(60, 24, 76), strength=0.14),
        tunic=mat("tunic", (62, 156, 134), 0.9, mottle=0.06, scale=14, emit=(30, 96, 82), strength=0.16),
        crease=mat("crease", (128, 62, 42), 0.9),
        cream=mat("cream", (232, 214, 176), 0.9, emit=(150, 130, 96), strength=0.16),
        skin=mat("skin", (228, 158, 116), 0.9, emit=(178, 98, 56), strength=0.24),
        blush=mat("blush", (226, 104, 84), 0.9, emit=(150, 56, 40), strength=0.18),
        hair=mat("hair", (134, 66, 34), 0.8, mottle=0.14, scale=30, emit=(84, 34, 14), strength=0.14),
        sock=mat("sock", (82, 42, 28), 0.9, emit=(44, 20, 12), strength=0.12),
        mug=mat("mug", (214, 232, 222), 0.6, emit=(110, 130, 122), strength=0.14),
        mugdown=mat("mugdown", (232, 226, 212), 0.6, emit=(150, 134, 112), strength=0.22),    # stood on the ground: the fire lights it less
        string=mat("string", (232, 208, 164), 0.5, emit=(200, 172, 128), strength=0.2),
        hat=mat("hat", (150, 108, 66), 0.85, mottle=0.14, scale=20),
        hatband=mat("hatband", (44, 92, 100), 0.9),
        trouser=mat("trouser", (76, 72, 58), 0.9, mottle=0.1, scale=16),
        boot=mat("boot", (64, 40, 28), 0.7),
        dark=mat("dark", (16, 11, 13), 0.7),
        pack=mat("pack", (176, 118, 66), 0.9, mottle=0.1, scale=14, emit=(116, 72, 36), strength=0.22),
        strap=mat("strap", (66, 34, 24), 0.8),
        flap=mat("flap", (150, 90, 48), 0.9, mottle=0.1, scale=14, emit=(96, 52, 24), strength=0.2),
        roll=mat("roll", (170, 110, 82), 0.9, mottle=0.14, scale=18, emit=(100, 60, 42), strength=0.16),
        fox=mat("fox", (208, 84, 30), 0.95, mottle=0.14, scale=28, emit=(120, 42, 10), strength=0.14),
        foxwhite=mat("foxwhite", (238, 232, 218), 0.95, emit=(130, 124, 112), strength=0.14),
        foxblack=mat("foxblack", (30, 18, 18), 0.95),
        brush=mat("brush", (224, 108, 36), 0.95, mottle=0.1, scale=28, emit=(170, 66, 14), strength=0.24),
        lute=mat("lute", (206, 138, 66), 0.45, mottle=0.08, scale=30, emit=(110, 66, 24), strength=0.14),
        luterim=mat("luterim", (104, 56, 30), 0.6),
        neck=mat("neck", (148, 90, 48), 0.6, emit=(84, 46, 20), strength=0.14),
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
    bump = beds * 0.55 + bnoise.noise(Vector((c * 0.022, warp * 0.03, 4.0))) * 0.22
    return 11.2 - 2.6 * up + bump


def build_rock(comp: dict) -> None:
    poly = comp["opening"]
    step = 4.0
    cols, rows = np.arange(-36, 361, step), np.arange(*comp.get("rock_rows", (-30, 175)), step)
    rng = random.Random(5)
    verts, faces, index = [], [], []
    for r in rows:
        for c in cols:
            jc, jr = c + rng.uniform(-0.6, 0.6), r + rng.uniform(-0.6, 0.6)
            d = rock_d(jc, jr) + rng.uniform(-0.01, 0.01)
            verts.append(world(jc, jr, d))
    n = len(cols)
    for j in range(len(rows) - 1):
        for i in range(n - 1):
            a = j * n + i
            for tri, (c, r) in (((a, a + 1, a + n), (cols[i] + 1.3, rows[j] + 1.3)), ((a + 1, a + n + 1, a + n), (cols[i] + 2.7, rows[j] + 2.7))):
                if not inside(poly, c, r):
                    faces.append(tri)
                    index.append(1 if bnoise.noise(Vector((c * 0.008, r * 0.04, 9.0))) > 0.28 else 0)
    mesh("rock", verts, faces, M["rock"], "static", smooth=True, mats=[M["rock"], M["rockdark"]], index=index)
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
            size = rng.uniform(5.5, 9.0)
            d = rock_d(c, r) - 0.25
            at = (c + nx * size * 0.55, r + ny * size * 0.55)
            blob(f"lip{k}", world(*at, d), px(size * 1.15, d), px(size, d), px(size * 0.85, d), M["rock" if k % 3 else "rockdark"], "static",
                 sub=3, jitter=0.35, seed=200 + k)
            if ny < -0.3 and k % 2 == 0:                                 # hanging moss under the overhang
                for h in range(3):
                    mc = c + rng.uniform(-5, 5)
                    tube(f"hang{k}_{h}", [world(mc, r - 1, d - 0.35), world(mc + rng.uniform(-1.5, 1.5), r + rng.uniform(4, 11), d - 0.35)],
                         [px(1.1, d), px(0.25, d)], M["moss"], "static", sides=5)
            k += 1
    for i in range(12):                                                  # ledges on the wall
        c, r = rng.uniform(-10, 330), rng.uniform(8, 130)
        if any(inside(poly, c + dc, r) for dc in (-20, 0, 20)):
            continue
        d = rock_d(c, r)
        blob(f"ledge{i}", world(c, r, d + 0.05), px(rng.uniform(12, 30), d), px(5, d), px(rng.uniform(2.0, 4), d), M["rock" if i % 2 else "rockdark"],
             "static", sub=2, jitter=0.2, seed=400 + i)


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
    ys = np.concatenate([np.linspace(comp.get("ground_from", 3), 14, 120), np.linspace(14.3, 40, 60), np.linspace(42, 200, 40)])
    verts = []
    for y in ys:
        for x in xs:
            far = min(1.0, max(0.0, (math.hypot(x - fire.x, y - fd) - 2.0) / 4.0))
            z = far * 0.10 * bnoise.noise(Vector((x * 0.6, y * 0.6, 3.0))) + 0.012 * bnoise.noise(Vector((x * 4.0, y * 4.0, 1.0)))
            verts.append((x, y, z))
    nx = len(xs)
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(len(ys) - 1) for i in range(nx - 1)]
    mesh("ground", verts, faces, dry_earth(comp) if comp.get("dry_floor") else M["earth"], "static")
    if comp.get("dry_floor"):
        floor_things(comp)
    rng = random.Random(4)
    for i in range(150):
        d, col, r = rng.uniform(6.2, 13.0), rng.uniform(2, 318), rng.uniform(0.6, 2.0)
        if abs(col - fc) < 46 and abs(d - fd) < 1.3:
            continue
        blob(f"peb{i}", world(col, ground_row(d), d), px(r * 1.4, d), px(r, d), px(r * 0.7, d), M["pebble"], "static", sub=1, jitter=0.4, seed=i)
    lo, hi = 2, 208                                                       # ferns out in the wet, past the lip
    for i in range(34):
        d, col = rng.uniform(11.6, 15.0), rng.uniform(lo, hi)
        base = world(col, ground_row(d) + 1, d)
        for j in range(7):
            a = math.radians(-80 + j * 26 + rng.uniform(-8, 8))
            long = rng.uniform(8, 16)
            tip = world(col + math.sin(a) * long, ground_row(d) - math.cos(a) * long * 0.8, d - 0.1)
            mid = base.lerp(tip, 0.55) + Vector((0, 0, px(3.5, d)))
            tube(f"fern{i}_{j}", [base, mid, tip], [px(1.0, d), px(1.6, d), px(0.2, d)], M["fern"], "static", sides=4)


def dry_earth(comp: dict):
    """Warm dry earth with a soft, short patch of shade where the fox lies, painted in so no light throws her shape across the floor."""
    col, d, s = comp["fox"]
    near = 630.0 / (ground_row(d) + 3 - st.HORIZON)                      # the ground seen just under her on screen
    at = world(col + s * 2, st.HORIZON + 630.0 / near, near)
    m = mat("dryearth", (76, 56, 42), 0.95, mottle=0.15, scale=3)
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    colour = bsdf.inputs["Base Color"].links[0].from_socket

    def node(kind, **props):
        n = nt.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    geo, away, squash, dist = (node("ShaderNodeNewGeometry"), node("ShaderNodeVectorMath", operation="SUBTRACT"),
                               node("ShaderNodeVectorMath", operation="MULTIPLY"), node("ShaderNodeVectorMath", operation="LENGTH"))
    nt.links.new(geo.outputs["Position"], away.inputs[0])
    away.inputs[1].default_value = (at.x, at.y, at.z)
    nt.links.new(away.outputs[0], squash.inputs[0])
    squash.inputs[1].default_value = (1 / px(40, near), 1 / 0.36, 0.0)
    nt.links.new(squash.outputs[0], dist.inputs[0])
    shade = node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    for k, v in (("From Min", 0.45), ("From Max", 1.2), ("To Min", 0.32), ("To Max", 1.0)):
        shade.inputs[k].default_value = v
    nt.links.new(dist.outputs["Value"], shade.inputs["Value"])
    scaled = node("ShaderNodeVectorMath", operation="SCALE")
    nt.links.new(colour, scaled.inputs[0])
    nt.links.new(shade.outputs["Result"], scaled.inputs["Scale"])
    nt.links.new(scaled.outputs[0], bsdf.inputs["Base Color"])
    return m


def floor_things(comp: dict) -> None:
    """A few small stones, twigs and fallen leaves on the near floor. (col, row) of the wide picture's grid, all on the ground."""
    at = lambda col, row, up=0.0: world(col, row, 630.0 / (row - st.HORIZON)) + Vector((0, 0, up))
    deep = lambda row: 630.0 / (row - st.HORIZON)
    for k, (col, row, r) in enumerate(((203, 197, 4.2), (211, 200, 2.6), (279, 185, 3.6), (270, 188, 2.2), (116, 204, 3.0))):
        d = deep(row)
        blob(f"floorstone{k}", at(col, row, 0.012), px(r * 1.3, d), px(r, d), px(r * 0.65, d), M["pebble"], "static", sub=2, jitter=0.4, seed=80 + k)
    for k, pts in enumerate((((228, 195), (240, 198), (254, 197)), ((240, 198), (246, 193)), ((262, 204), (274, 200)), ((184, 182), (196, 184)))):
        path = [at(c, r, 0.014) for c, r in pts]
        tube(f"floortwig{k}", path, [px(1.1, deep(pts[0][1]))] * len(path), M["trunk"], "static", sides=6)
    leaf = mat("leaf", (172, 100, 34), 0.9, mottle=0.3, scale=30, emit=(120, 60, 14), strength=0.08)
    for k, (col, row) in enumerate(((188, 204), (222, 184), (246, 204), (288, 199), (152, 203), (207, 176))):
        d = deep(row)
        blob(f"floorleaf{k}", at(col, row, 0.012), px(5.0, d), px(3.6, d), px(1.2, d), leaf, "static", sub=2, jitter=0.5, seed=90 + k)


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


def build_sticks(comp: dict) -> None:
    """A few sticks laid by for the fire, just in front of where the musician sits."""
    hc, hd, hs = comp["who"]
    for k, (x0, y0, x1, y1, dy) in enumerate(((3, 3, 24, 6, -0.90), (5, 7, 23, 2, -0.95), (8, 2, 22, 3, -1.02))):
        tube(f"pile{k}", [world(hc + hs * x0 * SIZE, ground_row(hd) - y0 * SIZE, hd + dy), world(hc + hs * x1 * SIZE, ground_row(hd) - y1 * SIZE, hd + dy)],
             [px(1.5 * SIZE, hd), px(1.2 * SIZE, hd)], M["frontlog"], "static", sides=8, smooth=False)


# ------------------------------------------------------------------------------------------------ musician, lute, fox
def build_musician(comp: dict, p: dict) -> None:
    """Sat against the pack with a mug on the knees: a violet cloak, ochre sleeves, a braid, a feathered hat and a quiet smile."""
    hip_col, d, s = comp["who"]
    g = "who"
    base = ground_row(d)
    P = lambda x, y, dy=0.0: world(hip_col + s * x * SIZE, base - y * SIZE, d + dy)   # x: art px towards the fire, y: up from the ground
    R = lambda n: px(n * SIZE, d)
    lift = math.sin(2 * math.pi * p["breath"] / rainpose.BREATHS) * 0.45                # breathing raises the head and shoulders a little

    pc, pr = -30, 17
    blob("pack", P(pc, pr, 0.42), R(15), R(11), R(17), M["pack"], g, sub=3, jitter=0.14, seed=3)
    blob("flap", P(pc + 1, pr + 8, 0.30), R(13), R(9), R(7), M["flap"], g, sub=3, jitter=0.1, seed=8)
    tube("roll", [P(pc - 8, pr + 17, 0.20), P(pc + 8, pr + 17, 0.18)], [R(5.0)] * 2, M["roll"], g, sides=12)
    for k, x in enumerate((-4, 4)):
        tube(f"rollstrap{k}", [P(pc + x - 0.9, pr + 17, 0.19), P(pc + x + 0.9, pr + 17, 0.19)], [R(5.4)] * 2, M["strap"], g, sides=12, smooth=False)
        tube(f"packstrap{k}", [P(pc + x, pr + 15, 0.02), P(pc + x, pr + 4, -0.08), P(pc + x, pr - 12, 0.06)], [R(1.5)] * 3, M["strap"], g, sides=8)
        blob(f"buckle{k}", P(pc + x, pr + 1, -0.16), R(1.7), R(1.3), R(1.7), M["cream"], g, sub=2)

    for k, (knee, foot, dy) in enumerate((((22, 31), (31, 4), 0.20), ((17, 34), (23, 4), -0.18))):
        tube(f"leg{k}", [P(0, 9, dy), P(knee[0] / 2, (9 + knee[1]) / 2 + 1, dy), P(*knee, dy), P((knee[0] + foot[0]) / 2, (knee[1] + foot[1]) / 2, dy),
                         P(foot[0], foot[1] + 2, dy)], [R(8.6), R(7.8), R(6.8), R(5.6), R(5.0)], M["trouser"], g, sides=20, fold=0.07, folds=5)
        tube(f"boot{k}", [P(foot[0] - 1, foot[1] + 10, dy), P(foot[0], foot[1], dy), P(foot[0] + 9, foot[1] - 1, dy - 0.04)],
             [R(6.0), R(6.0), R(4.0)], M["boot"], g)
        tube(f"bootfold{k}", [P(foot[0] - 1.2, foot[1] + 11, dy), P(foot[0] - 0.8, foot[1] + 8, dy)], [R(6.8)] * 2, M["strap"], g, smooth=False)

    # the cloak: from the shoulders down the back in folds, pooling on the ground, with a collar over the shoulders
    tube("cloak", [P(-7, 44, 0.06), P(-9, 36, 0.12), P(-11, 25, 0.14), P(-13, 13, 0.14), P(-14, 3, 0.10)], [R(7), R(13), R(13.5), R(13), R(17)],
         M["coat"], g, sides=40, fold=0.20, folds=8, depth=0.9)
    tube("torso", [P(1, 10), P(-3, 21), P(-5, 32), P(-6, 43)], [R(10), R(9.6), R(10.4), R(5)], M["tunic"], g, sides=24, fold=0.05, folds=6)
    tube("skirt", [P(-3, 13, 0.05), P(3, 9, -0.02), P(9, 7, -0.04)], [R(10), R(8), R(4)], M["tunic"], g, sides=20, fold=0.14, folds=7)
    tube("belt", [P(0, 12, -0.02), P(-1.6, 16, -0.02)], [R(10.8)] * 2, M["boot"], g, sides=24)
    tube("mantle", [P(-7, 45, 0.02), P(-9, 39, -0.02), P(-11, 31, 0.0), P(-12, 25, 0.02)], [R(5.5), R(11), R(11.5), R(8)], M["coat"], g,
         sides=40, fold=0.14, folds=7)
    tube("lapel", [P(-3, 44, -0.20), P(-1, 35, -0.30), P(-1, 24, -0.26), P(1, 17, -0.20)], [R(1.6), R(2.6), R(2.4), R(1.4)], M["coatshade"], g, sides=10)
    tube("scarf", [P(-13, 43, -0.20), P(-8, 41, -0.56), P(-2, 41.5, -0.58), P(3, 44.5, -0.30)], [R(2.6), R(3.6), R(3.4), R(2.2)], M["cream"], g)

    tube("capelet", [P(-7, 43.5, -0.34), P(-11, 39, -0.58), P(-13, 32, -0.66), P(-14.5, 24, -0.62)], [R(4.0), R(7.4), R(8.0), R(7.0)],
         M["coat"], g, sides=36, fold=0.20, folds=7, depth=0.55)
    tube("hem", [P(-7.5, 24, -0.84), P(-11, 22.5, -0.90), P(-15, 23, -0.88), P(-21, 21.5, -0.78)], [R(1.0)] * 4, M["coatshade"], g, sides=8)
    for k, (x0, x1, x2) in enumerate(((-13, -17, -18), (-17, -22, -26))):
        tube(f"crease{k}", [P(x0, 22, -0.42), P(x1, 12, -0.45), P(x2, 2, -0.40)], [R(0.7), R(1.7), R(0.9)], M["coatshade"], g, sides=8)

    # knees up, both hands round a mug resting on them; the actions move the arms, the mug and a stick for the fire
    mx, my, mdy = p["mug"]
    mug = M["mug"] if my >= 32 else M["mugdown"]              # the same off-white in the shadow by the ground, not the sky's teal
    arms = (("far", (-3, 40 + lift), p["fel"], p["fhand"], p["fdy"]), ("near", (-9, 39 + lift), p["nel"], p["nhand"], p["ndy"]))
    for name, sh, el, hand, dy in arms:
        tube(f"arm{name}", [P(*sh, dy * 0.5), P((sh[0] + el[0]) / 2, (sh[1] + el[1]) / 2, dy), P(*el, dy), P((el[0] + hand[0]) / 2, (el[1] + hand[1]) / 2, dy),
                            P(*hand, dy)], [R(5.6), R(5.4), R(5.0), R(4.6), R(3.6)], M["tunic"], g, sides=18, fold=0.10, folds=5)
        dx, dz = hand[0] - el[0], hand[1] - el[1]
        n = math.hypot(dx, dz)
        ux, uz = dx / n, dz / n
        tube(f"cuff{name}", [P(hand[0] - ux * 3.6, hand[1] - uz * 3.6, dy), P(hand[0] - ux * 0.8, hand[1] - uz * 0.8, dy)], [R(4.4)] * 2, M["coatshade"], g,
             smooth=False)
    tube("mug", [P(mx, my - 5, mdy), P(mx, my + 5, mdy)], [R(4.8)] * 2, mug, g, sides=18, smooth=False)
    tube("mugrim", [P(mx, my + 4.6, mdy - 0.005), P(mx, my + 5.6, mdy - 0.005)], [R(5.1)] * 2, M["hatband"], g, sides=18, smooth=False)
    tube("handle", [P(mx + 4, my + 3, mdy), P(mx + 8.4, my + 2, mdy), P(mx + 8.4, my - 2, mdy), P(mx + 4, my - 3, mdy)], [R(1.2)] * 4, mug, g, sides=8)
    nx, ny = p["nhand"]
    H = lambda x, y, dy: P(nx + (x - 15.0) * HAND, ny + (y - 42.0) * HAND, dy + p["ndy"] + 0.44)    # the near hand, drawn small round its wrist
    h = lambda n: R(n * HAND)
    blob("palm", H(14.8, 42, -0.50), h(3.4), h(3.0), h(4.2), M["skin"], g)
    for k, y in enumerate((45.2, 41.9, 38.6)):                              # fingers wrapped round the near side of the mug
        tube(f"finger{k}", [H(15.5, y, -0.56), H(19, y + 0.3, -0.60), H(22.6, y - 0.2, -0.54)], [h(1.55), h(1.45), h(1.25)], M["skin"], g, sides=10)
    for k, y in enumerate((43.55, 40.25)):
        tube(f"gap{k}", [H(16.5, y, -0.66), H(19.5, y + 0.2, -0.69), H(23.0, y - 0.3, -0.64)], [h(0.45)] * 3, M["crease"], g, sides=6)
    tube("thumbgap", [H(15.6, 46.7, -0.66), H(20.0, 47.2, -0.64)], [h(0.5)] * 2, M["crease"], g, sides=6)
    tube("thumb", [H(14.5, 45, -0.54), H(16.5, 49, -0.54), H(19.5, 50, -0.50)], [h(1.8), h(1.5), h(1.1)], M["skin"], g, sides=8)
    blob("farhand", P(p["fhand"][0] + 4.2, p["fhand"][1] + 0.5, p["fdy"] - 0.18), R(2.1), R(2.0), R(3.0), M["skin"], g)

    if p["stick"][4]:
        sx, sy, sdy, ang = p["stick"][:4]
        ux, uy = math.cos(math.radians(ang)) * 11.0, math.sin(math.radians(ang)) * 11.0
        tube("stick", [P(sx - ux, sy - uy, sdy), P(sx + ux, sy + uy, sdy)], [R(1.5), R(1.2)], M["frontlog"], g, sides=8, smooth=False)

    # the head, turned towards the viewer: K(forward, side, up), S(angle from the nose, elevation) on its surface
    hx, hy = -4.0, 55.0 + lift
    before = set(coll(g).objects)
    centre = P(hx, hy, -0.10)
    fwd = Vector((s * math.cos(YAW), -math.sin(YAW), 0.0))
    side = Vector((-s * math.sin(YAW), -math.cos(YAW), 0.0))
    K = lambda f, n, u: centre + fwd * R(f) + side * R(n) + Vector((0, 0, R(u)))

    def S(phi, el, lift=0.0):
        a, e, r = math.radians(phi), math.radians(el), HEAD + lift
        return K(r * math.cos(e) * math.cos(a), r * math.cos(e) * math.sin(a), r * math.sin(e))

    def ball(name, at, rad, m, sub=3, jitter=0.0, seed=0):
        blob(name, at, R(rad), R(rad), R(rad), M[m], g, sub=sub, jitter=jitter, seed=seed)

    ball("head", centre, HEAD, "skin", sub=4)
    ball("nose", S(2, -9, 0.3), 1.7, "skin", sub=2)
    for k, phi in enumerate((-24, 27)):                                      # closed, content eyes
        if p["eyes"]:
            ball(f"eye{k}", S(phi, -1, 0.1), 1.25, "dark", sub=2)
            continue
        tube(f"eye{k}", [S(phi - 12, 2, 0.45), S(phi - 5, -2.5, 0.55), S(phi + 5, -2.5, 0.55), S(phi + 12, 2, 0.45)], [R(0.55), R(0.8), R(0.8), R(0.55)],
             M["dark"], g, sides=8)
    for k, phi in enumerate((-24, 27)):
        ball(f"blush{k}", S(phi * 1.5, -19, -1.7), 2.3, "blush", sub=2)
    tube("mouth", [S(-14, -25, 0.3), S(-6, -31, 0.45), S(8, -31, 0.45), S(16, -25, 0.3)], [R(0.25), R(0.4), R(0.4), R(0.25)], M["crease"], g, sides=8)

    ball("haircap", K(-3.0, -0.4, 2.0), 10.5, "hair", sub=4)
    for k, (phi, el, rad) in enumerate(((-38, 34, 3.4), (-14, 42, 3.6), (10, 43, 3.6), (34, 39, 3.5), (58, 30, 3.3))):
        ball(f"fringe{k}", S(phi, el, -0.8), rad, "hair", jitter=0.12, seed=20 + k)
    for name, n in (("lockn", 1.0), ("lockf", -1.0)):
        tube(name, [K(2.5, 8.2 * n, 5), K(0.5, 10.0 * n, -2), K(-1.0, 9.6 * n, -9), K(-0.5, 8.0 * n, -14)], [R(3.0), R(3.2), R(2.6), R(0.8)], M["hair"], g)
    tube("hairback", [K(-5.0, 0, 2), K(-7.5, 0, -6), K(-7.5, 0, -13), K(-6.5, 0, -18)], [R(8.6), R(8.2), R(6.0), R(1.5)], M["hair"], g, sides=20, fold=0.10, folds=6)
    headparts = set(coll(g).objects) - before
    before = set(coll(g).objects)
    braid = ((-10.8, 49.0), (-10.9, 43.0), (-10.4, 37.0), (-9.6, 32.0), (-9.2, 28.0))       # the braid over her shoulder: one plait,
    tube("braid", [P(x, y, -0.96) for x, y in braid], [R(r) for r in (2.9, 2.8, 2.5, 2.1, 1.6)], M["hair"], g, sides=16)
    for k, y in enumerate((45.5, 41.5, 37.5, 33.8, 30.4)):                        # its strands crossing: shallow chevrons, not beads
        x, w = float(np.interp(y, [p[1] for p in braid[::-1]], [p[0] for p in braid[::-1]])), 2.5 - k * 0.25
        tube(f"plait{k}", [P(x - w, y + 1.2, -1.10), P(x, y - 1.0, -1.20), P(x + w, y + 1.2, -1.10)], [R(0.42)] * 3, M["sock"], g, sides=6)
    ball("tie", P(-9.2, 26.8, -0.98), 1.9, "hatband", sub=2)
    tube("tassel", [P(-9.1, 25.6, -0.98), P(-8.8, 21.6, -0.98)], [R(1.8), R(0.4)], M["hair"], g, sides=8)

    before = set(coll(g).objects)
    # the wide hat, pushed back off the face, with a long pale feather
    rot = Matrix.Rotation(math.radians(13), 3, fwd.cross(Vector((0, 0, 1))))
    U = lambda f, n, u: centre + rot @ (K(f, n, u) - centre)
    blob("brim", U(-1.5, 0, 8.6), R(15.0), R(15.0), R(1.5), M["hat"], g, sub=4, rot=rot)
    tube("crown", [U(-2.0, 0, 9), U(-2.8, 0, 15.5), U(-4.2, 0, 19.5)], [R(9.6), R(8.2), R(5.2)], M["hat"], g, sides=24)
    tube("hatband", [U(-2.1, 0, 10), U(-2.4, 0, 12.8)], [R(9.9)] * 2, M["hatband"], g, sides=24, smooth=False)
    tube("feather", [P(hx - 6, hy + 12, -0.62), P(hx - 14, hy + 20, -0.62), P(hx - 23, hy + 24, -0.62), P(hx - 31, hy + 23, -0.62)],
         [R(0.7), R(3.0), R(2.5), R(0.3)], M["cream"], g, sides=8, depth=0.3)
    hat = set(coll(g).objects) - before
    # turn and tip the head about the neck (the hat goes with it), then push the hat back further by the hand
    up = Vector((0, 0, 1))
    neck = P(hx, hy - 8, -0.10)
    turn = Matrix.Rotation(math.radians(-s * (p["yaw"] - math.degrees(YAW))), 4, up)
    look = turn.to_3x3() @ fwd
    move = Matrix.Translation(neck) @ Matrix.Rotation(math.radians(p["pitch"]), 4, look.cross(up)) @ turn @ Matrix.Translation(-neck)
    top = move @ U(-2.0, 0, 9.0)
    push = Matrix.Translation(top) @ Matrix.Rotation(math.radians(p["hat"]), 4, look.cross(up)) @ Matrix.Translation(-top)
    for o in headparts:
        o.data.transform(move)
    for o in hat:
        o.data.transform(push @ move)


def build_lute(comp: dict, p: dict) -> None:
    """A lute, stood with its neck against the pack or, in the strum, in the musician's lap."""
    col, up, ddy, tilt = p["lute"]
    d = comp["who"][1] + ddy
    s = comp["who"][2]
    base = ground_row(comp["lute"][1]) - up
    P = lambda x, y, dy=0.0: world(col + s * x * LUTE_SIZE, base - y * LUTE_SIZE, d + dy)    # x: towards the pack's owner
    R = lambda n: px(n * LUTE_SIZE, d)
    g = "who"
    lean = math.radians(tilt)
    ax, ay = math.sin(lean), math.cos(lean)
    A = lambda u, side=0.0, dy=0.0: P(u * ax + side * ay, u * ay - side * ax, dy)   # u: up the lute's length
    tube("bowl", [A(1, 0, 0.02), A(6, 0, 0), A(13, 0), A(20, 0), A(26, 0), A(30, 0)], [R(4), R(10.5), R(13), R(11), R(6.5), R(3.2)], M["luterim"], g,
         sides=24, depth=0.5)
    tube("face", [A(3, 0, -0.14), A(7, 0, -0.16), A(13, 0, -0.17), A(19, 0, -0.16), A(25, 0, -0.14), A(28, 0, -0.13)],
         [R(3.4), R(8.8), R(11), R(9.2), R(5.0), R(2.0)], M["lute"], g, sides=24, depth=0.25)
    tube("hole", [A(17.5, 0, -0.22), A(17.5, 0, -0.245)], [R(3.6)] * 2, M["dark"], g, sides=16, smooth=False)
    tube("bridge", [A(8, -4.5, -0.23), A(8, 4.5, -0.23)], [R(1.1)] * 2, M["neck"], g, sides=6)
    tube("neck", [A(27, 0, -0.14), A(54, 0, -0.14)], [R(3.4), R(3.0)], M["neck"], g, sides=10)
    for k, u in enumerate((33, 39, 45, 50)):
        tube(f"fret{k}", [A(u, -3.3, -0.19), A(u, 3.3, -0.19)], [R(0.45)] * 2, M["dark"], g, sides=5)
    tube("pegbox", [A(53, 0, -0.14), A(62, -7, -0.12)], [R(3.2), R(2.4)], M["neck"], g, sides=8)          # bent back, as a lute's is
    for k, u in enumerate((56.0, 60.0)):
        tube(f"peg{k}", [A(u, -8.0 - k, -0.16), A(u, 2.0 - k * 2, -0.16)], [R(1.1)] * 2, M["cream"], g, sides=6)
    for k, side in enumerate((-1.5, 1.5)):
        tube(f"string{k}", [A(8, side * 1.3, -0.27), A(27, side, -0.27), A(54, side, -0.23)], [R(0.3)] * 3, M["string"], g, sides=5)


def build_fox(comp: dict, p: dict) -> None:
    """A fox curled asleep: big upright ears, white cheeks, black socks, a white-tipped brush wrapped round its nose side."""
    col, d, s = comp["fox"]
    g = "fox"
    base = ground_row(d)
    P = lambda x, y, dy=0.0: world(col + s * x, base - y, d + dy)            # x: towards the fire
    R = lambda n: px(n, d)
    swell = math.sin(2 * math.pi * p["breath"] / rainpose.BREATHS)
    blob("body", P(-6, 13 + 0.4 * swell), R(19), R(13), R(11.5 + 0.7 * swell), M["fox"], g, sub=4)
    blob("haunch", P(-16, 11.5, -0.10), R(11), R(11), R(10), M["fox"], g)
    hx, hy = 12.0 + 2.0 * p["lift"], 14.0 + 9.0 * p["lift"]
    blob("foxhead", P(hx, hy, -0.32), R(9.4), R(8.4), R(8.0), M["fox"], g, sub=4)
    for side in (-1, 1):
        blob(f"cheek{side}", P(hx + side * 4.4 + 1, hy - 3.2, -0.42), R(5.0), R(3.6), R(3.6), M["foxwhite"], g)
        base_x = hx + side * 5.4
        lean = side * (1.0 - 1.9 * (p["ear"] if side == -1 else 0.3 * p["ear"]))          # a flick swings the near ear over
        tube(f"ear{side}", [P(base_x, hy + 4, -0.34), P(base_x + lean * 2.0, hy + 11, -0.36), P(base_x + lean * 3.6, hy + 18 - abs(lean - side), -0.36)],
             [R(4.6), R(2.8), R(0.2)], M["fox"], g, sides=8, depth=0.5)
        tube(f"inner{side}", [P(base_x + lean * 0.4, hy + 5.5, -0.46), P(base_x + lean * 1.9, hy + 11, -0.47)], [R(2.2), R(0.6)], M["foxwhite"], g,
             sides=6, depth=0.3)
        tube(f"eartip{side}", [P(base_x + lean * 2.7, hy + 14 - abs(lean - side), -0.40), P(base_x + lean * 3.7, hy + 18.6 - abs(lean - side), -0.40)], [R(1.9), R(0.2)], M["foxblack"], g,
             sides=8, depth=0.5)
        if p["eyes"]:
            blob(f"eye{side}", P(hx + side * 4.4 + 1, hy + 0.8, -0.74), R(1.3), R(1.0), R(0.8 if p["eyes"] == 1 else 1.5), M["foxblack"], g, sub=2)
        else:
            tube(f"eye{side}", [P(hx + side * 6.8 + 1, hy + 1.6, -0.70), P(hx + side * 4.4 + 1, hy - 0.2, -0.72), P(hx + side * 1.8 + 1, hy + 0.9, -0.70)],
                 [R(0.75), R(0.95), R(0.75)], M["foxblack"], g, sides=6)
    tube("muzzle", [P(hx + 1, hy - 2.2, -0.45), P(hx + 2.6, hy - 5.6 + 1.5 * p["yawn"], -0.66)], [R(4.0), R(2.0)], M["foxwhite"], g)
    blob("foxnose", P(hx + 2.9, hy - 5.6 + 1.5 * p["yawn"], -0.73), R(1.7), R(1.6), R(1.5), M["foxblack"], g, sub=2)
    if p["yawn"] > 0.05:                                                     # the mouth opens under the muzzle
        gape = p["yawn"]
        blob("gape", P(hx + 2.4, hy - 6.2 - 1.6 * gape, -0.70), R(2.4), R(1.6), R(0.6 + 2.4 * gape), M["crease"], g, sub=2)
        tube("jaw", [P(hx + 0.6, hy - 5.0 - 3.0 * gape, -0.50), P(hx + 2.4, hy - 7.0 - 3.6 * gape, -0.68)], [R(2.4), R(1.0)], M["foxwhite"], g)
    for k, (y, end, dy) in enumerate(((6.4, 33.0, -0.40), (2.4, 30.0, -0.80))):   # forelegs stretched out past the chin, dark stockings at the ends
        tube(f"foreleg{k}", [P(2, 9, dy + 0.1), P(11, y + 0.6, dy), P(end - 3.5, y, dy)], [R(4.4), R(2.9), R(2.4)], M["fox"], g, sides=12)
        tube(f"sock{k}", [P(end - 4.4, y, dy), P(end - 2, y - 0.1, dy), P(end + 0.6, y - 0.3, dy - 0.02)], [R(2.45), R(2.3), R(2.5)], M["sock"], g, sides=12)
    tube("brush", [P(-24, 14, -0.10), P(-28, 7, -0.40), P(-23, 3.8, -0.70), P(-15, 3.8, -0.86), P(-8, 4.0, -0.90)], [R(3.6), R(6.0), R(6.6), R(6.2), R(5.6)],
         M["brush"], g, sides=18)
    tube("brushtip", [P(-10, 4.0, -0.91), P(-4, 4.2, -0.92), P(3, 5.0, -0.92)], [R(5.8), R(4.4), R(0.7)], M["foxwhite"], g, sides=18)
    if comp.get("dry_floor"):                             # her shade is in the floor itself (dry_earth), so she casts none
        for o in coll(g).objects:
            o.visible_shadow = False


# ------------------------------------------------------------------------------------------------ lights
def lights(comp: dict) -> dict:
    """Returns {receiver list: whose new objects join it}, for re-linking rebuilt characters."""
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
    light("fire", "POINT", fire + Vector((0, -0.05, 0.60)), (1.0, 0.44, 0.11), 185.0, 0.30)
    light("fire_high", "POINT", fire + Vector((0, -0.30, 1.30)), (1.0, 0.54, 0.18), 80.0, 0.45)
    light("fire_front", "POINT", fire + Vector((0.3 * comp["who"][2], -1.0, 0.8)), (1.0, 0.60, 0.28), 16.0, 0.35)
    meshes = [o for o in bpy.context.scene.collection.all_objects if o.type == "MESH"]
    floor = [o for o in meshes if o.name == "ground" or o.name.startswith(("floor", "peb"))]
    dry = comp.get("dry_floor")                            # under the overhang the floor gets no cool sky or rim light, only warmth
    light("sky", "SUN", (0, 0, 20), (0.30, 0.66, 0.72), 0.75, rot=(math.radians(46), math.radians(34), 0),
          only=[o for o in meshes if o not in floor] if dry else None)
    if dry:
        light("floor", "SUN", (0, 0, 20), (1.0, 0.60, 0.36), 0.40, rot=(0, 0, 0), only=floor)
        bpy.data.lights["floor"].use_shadow = False
    lit = [o for o in meshes if o.name not in FACE and not (dry and o in floor)]
    light("rim", "SUN", (0, 0, 20), (0.32, 0.80, 0.82), 1.1, rot=(math.radians(-55), math.radians(-30), 0), only=lit)   # not on the face
    hc, hd, hs = comp["who"]
    xc, xd, xs = comp["fox"]
    people = list(coll("who").objects) + list(coll("fox").objects)
    light("fill", "POINT", world(hc + hs * 56, ground_row(hd) - 70, hd - 1.4), (1.0, 0.70, 0.46), 62.0, 0.9, only=people)
    light("glow", "POINT", world(hc + hs * 62, ground_row(hd) - 58, hd - 0.55), (1.0, 0.52, 0.18), 24.0, 0.5, only=people)
    light("fill_fox", "POINT", world(xc + xs * 24, ground_row(xd) - 40, xd - 1.2), (1.0, 0.70, 0.46), 12.0, 0.6, only=people)
    rocks = [o for o in coll("static").objects if o.name.startswith(("rock", "lip", "ledge"))]     # a little fire bounced off the right wall
    light("bounce", "POINT", world(292, 112, 9.0), (1.0, 0.52, 0.22), 16.0, 0.8, only=rocks)
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = st.lin((34, 92, 100))
    bg.inputs["Strength"].default_value = 0.70
    return {n: bpy.data.collections[n + "_receivers"] for n in ("rim", "fill", "glow", "fill_fox") + (("sky",) if dry else ())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--only", default="", help="comma list of pose file names (rainpose.name) instead of all of them; for quick looks")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    comp = COMP
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials()
    for g in ("static", "front", "who", "fox"):
        coll(g)
    build_ground(comp)
    build_rock(comp)
    build_forest(comp)
    build_fire(comp)
    build_sticks(comp)

    def who(p: dict) -> None:
        build_musician(comp, p)
        build_lute(comp, p)

    def fox(p: dict) -> None:
        build_fox(comp, p)

    build = {"who": who, "fox": fox}
    idle = {"who": rainpose.WHO, "fox": rainpose.FOX}
    who(idle["who"])
    fox(idle["fox"])
    receivers = lights(comp)
    st.camera(a.samples)
    tmp = os.path.join(a.out, "_pass.exr")

    def put(group: str, p: dict) -> None:
        st.clear(group)
        build[group](p)
        for name, c in receivers.items():
            for o in coll(group).objects:
                if (name != "rim" or o.name not in FACE) and o.name not in c.objects:
                    c.objects.link(o)

    def save(name: str, **arrays) -> None:
        np.savez_compressed(os.path.join(a.out, name + ".tmp.npz"), **arrays)
        os.replace(os.path.join(a.out, name + ".tmp.npz"), os.path.join(a.out, name + ".npz"))
        print(f"DONE {name} {time.time() - t0:.1f}s", flush=True)

    st.show("static", "who", "fox")
    save("env", rgba=st.render(tmp).astype(np.float16))
    st.show("front")
    save("front", rgba=st.render(tmp).astype(np.float16))
    todo = rainpose.every_pose()
    if a.only:
        todo = {k: todo[k] for k in a.only.split(",")}
    for name, (group, p) in todo.items():
        put(group, p)
        st.show("static", "who", "fox")
        bpy.context.scene.eevee.taa_render_samples = a.samples
        rgba = st.render(tmp).astype(np.float16)
        st.show(group)                                     # alone, for where the rain may not be drawn
        bpy.context.scene.eevee.taa_render_samples = 8
        save(name, rgba=rgba, alpha=(np.clip(st.render(tmp)[..., 3], 0, 1) * 255).astype(np.uint8))
        put(group, idle[group])
    st.show("static")                                       # last: it replaces every material
    bpy.context.view_layer.material_override = st.depth_material()
    z = st.render(tmp)
    save("depth", z=np.where(z[..., 3] > 0.5, z[..., 0], np.inf).astype(np.float32))
    os.remove(tmp)
    print(f"DONE all {len(todo)} poses {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
