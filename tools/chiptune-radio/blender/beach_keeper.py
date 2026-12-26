"""Blender scene for the beach-keeper loop: an old lighthouse keeper in a yellow oilskin on a driftwood log by a driftwood bonfire, a cat
asleep on a blanket, a rowing boat pulled up on the sand and a lighthouse on a headland.

    Blender -b --factory-startup --python blender/beach_keeper.py -- --out DIR [--samples 32] [--only env,front]

The sibling of snowy_traveler.py, whose helpers it uses. Still layers only: `env` (sand, headland, boat, log and the characters at rest; the
sky and the sea are left transparent, beachfx.py draws them), `front` (the logs and stones drawn over the flame), `grass` (the framing dune
grass, which beachpack.py sways) and one image per character pose. Every mesh and material is made here.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise as bnoise

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snowy_traveler as st                                                     # noqa: E402  (the shared mesh, camera and render helpers)
from snowy_traveler import F, M, CAM_H, world, ground_row, px, lin, mat, coll, mesh, tube, blob, clear   # noqa: E402

FIRE_COL, FIRE_D = 196.0, 9.0
BREATHS, CAT_PHASES = 4, 12
POSES = ("idle", "sip1", "sip2", "look1", "look2", "reach1", "reach2")
CAT_POSES = ("rest", "ear", "tail1")


def materials() -> None:
    M.update(
        sand=mat("sand", (196, 154, 106), 0.95, mottle=0.14, scale=5.0),
        pebble=mat("pebble", (116, 108, 100), 0.9, mottle=0.3, scale=20),
        shell=mat("shell", (220, 196, 170), 0.7),
        rock=mat("rock", (44, 70, 70), 0.95, mottle=0.25, scale=0.09),
        turf=mat("turf", (30, 62, 48), 0.95, mottle=0.3, scale=0.2),
        tower=mat("tower", (214, 214, 200), 0.8, emit=(150, 170, 160), strength=0.25),
        red=mat("red", (150, 52, 40), 0.8, emit=(120, 40, 30), strength=0.2),
        glass=mat("glass", (255, 240, 190), 0.5, emit=(255, 232, 160), strength=3.0),
        drift=mat("drift", (182, 152, 118), 0.9, mottle=0.3, scale=18),
        bleached=mat("bleached", (176, 140, 108), 0.9, mottle=0.35, scale=28),
        driftcut=mat("driftcut", (190, 150, 108), 0.9, mottle=0.2, scale=30),
        seatwood=mat("seatwood", (122, 104, 90), 0.95, mottle=0.22, scale=9),        # the log the keeper sits on: weathered, not lit up
        seatgrain=mat("seatgrain", (58, 44, 36), 1.0),
        seatend=mat("seatend", (96, 70, 52), 0.95, mottle=0.2, scale=30),
        chestwhite=mat("chestwhite", (244, 222, 192), 0.95, emit=(170, 128, 88), strength=0.3),
        char=mat("char", (46, 28, 20), 0.9, emit=(255, 90, 20), strength=0.45),
        frontlog=mat("frontlog", (40, 24, 18), 1.0, emit=(255, 84, 16), strength=0.05, mottle=0.5, scale=25),
        ember=mat("ember", (80, 30, 10), 0.9, emit=(255, 110, 20), strength=5.0, mottle=0.6, scale=18),
        stone=mat("stone", (112, 108, 100), 0.9, mottle=0.3, scale=14),
        coat=mat("coat", (244, 190, 18), 0.55, mottle=0.05, scale=10, emit=(150, 104, 0), strength=0.22),
        coatshade=mat("coatshade", (196, 138, 14), 0.6, emit=(110, 70, 0), strength=0.14),
        cap=mat("cap", (168, 56, 46), 0.95, mottle=0.2, scale=40),
        capband=mat("capband", (132, 40, 36), 0.95),
        skin=mat("skin", (198, 128, 100), 0.9),
        nose=mat("nose", (202, 108, 88), 0.9),
        beard=mat("beard", (206, 208, 204), 0.95, mottle=0.12, scale=38),
        trouser=mat("trouser", (44, 54, 66), 0.9),
        boot=mat("boot", (48, 62, 50), 0.5),
        glove=mat("glove", (92, 62, 44), 0.9),
        mug=mat("mug", (214, 224, 214), 0.4, emit=(90, 100, 95), strength=0.2),
        mugrim=mat("mugrim", (36, 92, 110), 0.5),
        fur=mat("fur", (214, 128, 56), 0.95, mottle=0.22, scale=22),
        furdark=mat("furdark", (150, 72, 30), 0.95),
        furwhite=mat("furwhite", (232, 226, 214), 0.95),
        pink=mat("pink", (206, 120, 112), 0.9),
        dark=mat("dark", (20, 16, 18), 0.6),
        blanket=mat("blanket", (30, 112, 108), 0.95, mottle=0.16, scale=24),
        stripe=mat("stripe", (210, 196, 156), 0.95),
        hull=mat("hull", (196, 196, 178), 0.7, mottle=0.08, scale=8),
        hulllow=mat("hulllow", (40, 108, 104), 0.7, mottle=0.1, scale=8),
        boatin=mat("boatin", (96, 66, 44), 0.9),
        gunwale=mat("gunwale", (122, 70, 40), 0.7),
        grass=mat("grass", (132, 142, 84), 0.95),
        grassdry=mat("grassdry", (168, 144, 88), 0.95),
    )


# ------------------------------------------------------------------------------------------------ the still world
def shore_y(x: float) -> float:
    """How far out the dry sand reaches, metres."""
    return 15.6 + 0.9 * math.sin(x * 0.55 + 1.3) + 1.3 * bnoise.noise(Vector((x * 0.22, 2.0, 0.0))) + 0.35 * bnoise.noise(Vector((x * 1.3, 7.0, 0.0)))


def build_sand() -> None:
    xs = np.concatenate([np.linspace(-30, -8, 30), np.linspace(-7.9, 7.9, 220), np.linspace(8, 30, 30)])
    vs = np.linspace(0.0, 1.0, 170)
    verts = []
    for v in vs:
        for x in xs:
            y = 3.0 + (shore_y(x) - 3.0) * v
            far = min(1.0, max(0.0, (math.hypot(x - 0.7, y - 9.0) - 1.7) / 3.0))
            z = far * 0.06 * bnoise.noise(Vector((x * 0.5, y * 0.5, 3.0))) + 0.012 * bnoise.noise(Vector((x * 4.0, y * 4.0, 1.0)))
            z += 0.008 * math.sin((y + 0.5 * bnoise.noise(Vector((x * 0.8, y * 0.8, 4.0)))) * 16.0) * far          # wind ripples
            z *= min(1.0, (1.0 - v) * 9.0)
            verts.append((x, y, z))
    nx = len(xs)
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(len(vs) - 1) for i in range(nx - 1)]
    mesh("sand", verts, faces, M["sand"], "static")
    rng = random.Random(4)
    for i in range(170):
        d = rng.uniform(6.3, 13.5)
        col = rng.uniform(4, 316)
        r = rng.uniform(0.5, 1.7)
        if 150 < col < 245 and d < 10.5:
            continue
        blob(f"peb{i}", world(col, ground_row(d), d), px(r * 1.3, d), px(r, d), px(r * 0.7, d), M["shell" if i % 9 == 0 else "pebble"], "static", sub=1,
             jitter=0.3, seed=i)
    for i, (c0, c1, d, r) in enumerate(((22, 52, 6.6, 2.6), (230, 268, 6.5, 2.2), (286, 306, 7.6, 1.8), (150, 166, 12.6, 1.6))):   # driftwood litter
        a, b = world(c0, ground_row(d) - 1, d), world(c1, ground_row(d) + 1, d + 0.3)
        tube(f"litter{i}", [a, a.lerp(b, 0.5) + Vector((0, 0, px(2, d))), b], [px(r, d), px(r * 0.9, d), px(r * 0.4, d)], M["drift"], "static", sides=8)


def build_headland() -> None:
    d = 150.0
    top = [(-70, 50), (-20, 47), (8, 52), (26, 46), (54, 47), (66, 55), (74, 58), (82, 66), (92, 70)]
    cols = np.arange(-70, 93, 3.0)
    rows = np.interp(cols, [p[0] for p in top], [p[1] for p in top]) + np.array([1.8 * bnoise.noise(Vector((c * 0.11, 3.0, 0.0))) for c in cols])
    levels = 8
    verts, faces, index = [], [], []
    for j in range(levels + 1):
        u = j / levels
        for c, t in zip(cols, rows):
            row = 73.0 + (t - 73.0) * u
            bump = bnoise.noise(Vector((c * 0.09 + u, u * 5.0, 2.0))) * 8.0
            verts.append(world(c + 2.5 * bnoise.noise(Vector((c * 0.1, u * 6, 1.0))), row, d + bump - u * 3.0))
    n = len(cols)
    for j in range(levels):
        for i in range(n - 1):
            a = j * n + i
            faces += [(a, a + 1, a + n), (a + 1, a + n + 1, a + n)]
            index += [1 if j >= levels - 1 else 0] * 2
    mesh("headland", verts, faces, M["rock"], "static", smooth=False, mats=[M["rock"], M["turf"]], index=index)
    for i, (c, r, w) in enumerate(((68, 71.5, 7), (84, 72.5, 4), (99, 73, 2.6))):
        blob(f"skerry{i}", world(c, r, d - 6), px(w, d), px(w * 0.8, d), px(w * 0.45, d), M["rock"], "static", sub=2, jitter=0.5, seed=80 + i)
    # the lighthouse: LAMP below (beachfx.py) must stay on the lantern glass
    D = d - 8
    base = 48.0
    tube("tower", [world(40, base + 1, D), world(40, 24, D)], [px(5.2, D), px(3.4, D)], M["tower"], "static", sides=14)
    tube("band", [world(40, 39.5, D), world(40, 33.5, D)], [px(4.9, D), px(4.5, D)], M["red"], "static", sides=14)
    tube("gallery", [world(40, 24, D), world(40, 22.6, D)], [px(5.2, D)] * 2, M["dark"], "static", sides=14, smooth=False)
    tube("lantern", [world(40, 22.6, D), world(40, 16.5, D)], [px(3.0, D)] * 2, M["glass"], "static", sides=12)
    tube("roof", [world(40, 16.5, D), world(40, 12, D)], [px(4.2, D), px(0.4, D)], M["red"], "static", sides=12, smooth=False)
    tube("house", [world(48, 46, D), world(62, 46, D)], [px(3.6, D)] * 2, M["tower"], "static", sides=4, smooth=False)
    tube("houseroof", [world(47, 42.2, D), world(63, 42.2, D)], [px(2.4, D)] * 2, M["red"], "static", sides=3, smooth=False)
    for i, c in enumerate((51.0, 57.5)):
        blob(f"window{i}", world(c, 46, D - 4), px(1.2, D), px(0.5, D), px(1.3, D), M["glass"], "static", sub=1)


def build_boat() -> None:
    """A clinker rowing boat drawn up on the sand, stern to the fire, listing a little."""
    d = 11.4
    ground = ground_row(d)
    centre = world(268, ground, d)
    length, beam, depth = px(92, d), px(34, d), px(22, d)
    yaw = Matrix.Rotation(math.radians(-24), 3, "Z") @ Matrix.Rotation(math.radians(9), 3, "X")
    n, m = 17, 9

    def shell(scale: float, lift: float):
        verts = []
        for i in range(n):
            u = -1 + 2 * i / (n - 1)
            w = beam / 2 * scale * max(0.06, (1 - abs(u) ** 2.6) if u > 0 else (1 - abs(u) ** 3) * 0.86 + 0.14 * (1 - abs(u) ** 8))
            sheer = depth * (1.0 + 0.34 * u * u + 0.10 * u)
            for k in range(m):
                t = math.pi * k / (m - 1)                                        # from one gunwale under the keel to the other
                y = math.cos(t) * w
                z = sheer - math.sin(t) ** 0.6 * (sheer - depth * 0.05 - depth * 0.22 * abs(u) ** 3) * (1.0 if scale == 1.0 else 0.82) + lift
                verts.append(centre + yaw @ Vector((u * length / 2 * scale, y, z)))
        faces, index = [], []
        for i in range(n - 1):
            for k in range(m - 1):
                a = i * m + k
                faces.append((a, a + 1, a + m + 1, a + m))
                index.append(1 if 2 <= k <= 5 else 0)
        return verts, faces, index

    verts, faces, index = shell(1.0, 0.0)
    mesh("hull", verts, faces, M["hull"], "static", smooth=False, mats=[M["hull"], M["hulllow"]], index=index)
    iv, ifc, _ = shell(0.90, depth * 0.06)
    mesh("inside", iv, ifc, M["boatin"], "static", smooth=False)
    for side, k in enumerate((0, m - 1)):
        line = [verts[i * m + k] for i in range(n)]
        tube(f"gunwale{side}", line, [px(1.7, d)] * len(line), M["gunwale"], "static", sides=8)
    for i, u in enumerate((-0.35, 0.2)):
        w = beam / 2 * (1 - abs(u) ** 2.6) * 0.92
        tube(f"thwart{i}", [centre + yaw @ Vector((u * length / 2, -w, depth * 0.86)), centre + yaw @ Vector((u * length / 2, w, depth * 0.86))],
             [px(2.0, d)] * 2, M["gunwale"], "static", sides=6)
    stem = centre + yaw @ Vector((length / 2, 0, depth * 1.44))
    tube("stem", [stem, stem + yaw @ Vector((px(1, d), 0, px(5, d)))], [px(1.8, d), px(1.2, d)], M["gunwale"], "static", sides=8)
    a, b = world(246, ground - 30, d - 0.4), world(302, ground + 7, d - 1.1)          # an oar laid against her side
    tube("oar", [a, b], [px(1.3, d)] * 2, M["drift"], "static", sides=8)
    tube("blade", [b.lerp(a, 0.02), b + (b - a).normalized() * px(12, d)], [px(2.6, d), px(3.2, d)], M["drift"], "static", sides=8)


def build_fire() -> None:
    fire = world(FIRE_COL, ground_row(FIRE_D), FIRE_D)
    rng = random.Random(9)
    for k in range(12):
        a = 2 * math.pi * (k + 0.2) / 12
        c = fire + Vector((math.cos(a) * px(33, FIRE_D), math.sin(a) * 0.52, 0.03))
        blob(f"stone{k}", c, px(rng.uniform(4.6, 7.2), FIRE_D), 0.11, rng.uniform(0.06, 0.10), M["stone"], "front" if math.sin(a) < -0.2 else "static",
             sub=2, jitter=0.4, seed=60 + k)
    # driftwood leaning together, a loose teepee
    for k, (c0, r0, dy0, c1, r1, dy1) in enumerate(((164, 140, -0.05, 202, 108, 0.12), (230, 141, -0.05, 190, 106, 0.16), (176, 135, 0.40, 204, 112, 0.05),
                                                    (218, 134, 0.40, 188, 110, 0.05), (197, 138, 0.55, 194, 105, 0.10), (162, 144, -0.10, 206, 135, 0.20),
                                                    (232, 142, -0.15, 190, 137, 0.20))):
        a, b = world(c0, r0, FIRE_D + dy0), world(c1, r1, FIRE_D + dy1)
        mid = a.lerp(b, 0.5) + Vector((rng.uniform(-0.04, 0.04), 0, rng.uniform(-0.03, 0.03)))
        tube(f"firelog{k}", [a, mid, b], [0.072, 0.06, 0.04], M["char"], "static", sides=9, smooth=False)
    for k, (c0, r0, c1, r1) in enumerate(((166, 146, 208, 128), (229, 145, 186, 131))):       # these two cross in front of the flame
        a, b = world(c0, r0, FIRE_D - 0.44 - 0.03 * k), world(c1, r1, FIRE_D - 0.30)
        tube(f"frontlog{k}", [a, a.lerp(b, 0.45) + Vector((0, 0, 0.03)), b], [0.082, 0.07, 0.05], M["frontlog"], "front", sides=10, smooth=False)
        tube(f"frontend{k}", [a, a + (a - b).normalized() * 0.012], [0.062] * 2, M["ember"], "front", sides=10, smooth=False)
        s = a.lerp(b, 0.55)
        tube(f"frontstub{k}", [s, s + Vector(((-1) ** k * 0.09, -0.02, 0.11))], [0.033, 0.014], M["frontlog"], "front", sides=7, smooth=False)
    # pale driftwood ends spreading past the flame: what makes it read as a driftwood pile
    for k, (c0, r0, dy0, c1, r1, dy1, c2, r2) in enumerate(((156, 141, -0.20, 180, 127, 0.05, 172, 120), (238, 139, -0.20, 214, 125, 0.05, 224, 118),
                                                            (164, 128, 0.20, 188, 122, 0.30, 160, 117), (232, 127, 0.20, 206, 119, 0.30, 236, 112))):
        a, b = world(c0, r0, FIRE_D + dy0), world(c1, r1, FIRE_D + dy1)
        fork = a.lerp(b, 0.45)
        tube(f"branch{k}", [a, fork, b], [px(2.4, FIRE_D), px(3.2, FIRE_D), px(2.8, FIRE_D)], M["bleached"], "front" if dy0 < 0 else "static", sides=8)
        tube(f"branchfork{k}", [fork, world(c2, r2, FIRE_D + dy0)], [px(2.0, FIRE_D), px(0.7, FIRE_D)], M["bleached"],
             "front" if dy0 < 0 else "static", sides=6)
    blob("coals", fire + Vector((0, 0, 0.02)), px(25, FIRE_D), 0.36, 0.065, M["ember"], "static", sub=3, jitter=0.4, seed=5)


def build_seat() -> None:
    """One long weathered log, thick at the root end behind the cat and tapering to a broken end by the fire, with grain along it."""
    d = 9.2
    spine = [(158, 133.0, -0.16, 7.6), (138, 131.0, -0.10, 9.6), (108, 130.6, 0.0, 10.4), (78, 132.8, 0.10, 10.8), (48, 134.0, 0.22, 8.6)]     # col, row, dy, radius
    pts = [world(c, r, d + dy) for c, r, dy, _ in spine]
    rad = [px(w, d) for *_, w in spine]
    tube("seat", pts, rad, M["seatwood"], "static", sides=18, fold=0.07, folds=5)

    def along(u: float, turn: float, out: float = 1.04):
        """A point on the log's skin: u 0..1 from the fire end to the far one, turn from facing the camera (0) to straight up (90 degrees)."""
        i = min(int(u * (len(pts) - 1)), len(pts) - 2)
        f = u * (len(pts) - 1) - i
        a = math.radians(turn)
        return pts[i].lerp(pts[i + 1], f) + Vector((0, -math.cos(a), math.sin(a))) * ((rad[i] * (1 - f) + rad[i + 1] * f) * out)

    for k, (u0, u1, turn, wig, w) in enumerate(((0.02, 0.34, 44, 7, 0.75), (0.00, 0.22, 6, -8, 0.7), (0.10, 0.55, -24, 5, 0.65), (0.36, 0.72, 26, -6, 0.75),
                                                (0.55, 0.94, -4, 8, 0.65), (0.68, 0.98, 48, -5, 0.6))):
        line = [along(u0 + (u1 - u0) * t, turn + wig * math.sin(math.pi * 2 * t)) for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
        tube(f"seatgrain{k}", line, [px(w * s_, d) for s_ in (0.5, 1.0, 0.9, 1.0, 0.4)], M["seatgrain"], "static", sides=6)
    axis = (pts[0] - pts[1]).normalized()                                             # the broken end: a dark face, one ring and a heart
    for k, (part, m) in enumerate(((0.86, M["seatend"]), (0.56, M["seatgrain"]), (0.36, M["seatend"]))):
        tube(f"seatend{k}", [pts[0], pts[0] + axis * (0.008 + 0.006 * k)], [rad[0] * part] * 2, m, "static", sides=14, smooth=False)
    tube("stub", [pts[-1].lerp(pts[-2], 0.6), world(69, 117, d + 0.25), world(60, 110, d + 0.3)], [px(3.4, d), px(2.0, d), px(0.6, d)], M["seatwood"],
         "static", sides=8)


def build_static() -> None:
    build_sand()
    build_headland()
    build_boat()
    build_fire()
    build_seat()


def build_grass() -> None:
    rng = random.Random(31)
    for i, (col, d, h, n) in enumerate(((0, 6.4, 62, 46), (20, 6.0, 40, 30), (-6, 7.4, 70, 34), (318, 6.3, 60, 46), (296, 5.9, 34, 26),
                                        (326, 7.6, 66, 30))):
        root_row = min(178.0, ground_row(d))
        for k in range(n):
            c = col + rng.gauss(0, 7)
            tall = h * rng.uniform(0.45, 1.0)
            lean = rng.gauss(0, 13)
            a = world(c, root_row + rng.uniform(-2, 4), d + rng.uniform(-0.15, 0.15))
            m = world(c + lean * 0.35, root_row - tall * 0.66, d)
            b = world(c + lean, root_row - tall * (1.0 - min(0.35, abs(lean) / 50)), d)
            tube(f"blade{i}_{k}", [a, m, b], [px(1.15, d), px(0.8, d), px(0.15, d)], M["grass" if k % 3 else "grassdry"], "grass", sides=4)


# ------------------------------------------------------------------------------------------------ the characters
KD = 9.0                                     # the keeper's distance


def build_keeper(pose: str, breath: float) -> None:
    g, d = "keeper", KD
    P = lambda c, r, dy=0.0: world(c, r, d + dy)
    R = lambda n: px(n, d)
    lean = {"reach1": 3.0, "reach2": 6.0}.get(pose, 0.0)
    up = 0.7 * breath
    for k, (dy, hip, knee, foot) in enumerate(((0.18, (112, 119), (136, 118), (143, 141)), (-0.22, (109, 122), (132, 120), (136, 144)))):
        tube(f"leg{k}", [P(*hip, dy), P((hip[0] + knee[0]) / 2, (hip[1] + knee[1]) / 2 - 1, dy), P(*knee, dy), P(knee[0] + 1.5, knee[1] + 9, dy)],
             [R(8), R(7), R(6.4), R(5)], M["trouser"], g)
        tube(f"boot{k}", [P(knee[0] + 1.2, knee[1] + 7, dy), P(foot[0], foot[1] - 2, dy), P(foot[0] + 8, foot[1] + 0.5, dy - 0.04)],
             [R(5.8), R(5.2), R(3.8)], M["boot"], g)
        tube(f"bootcuff{k}", [P(knee[0] + 1.1, knee[1] + 6, dy), P(knee[0] + 1.4, knee[1] + 8.4, dy)], [R(6.4)] * 2, M["glove"], g, smooth=False)
    # the oilskin: a long coat, its tail hanging over the back of the log
    tube("torso", [P(108, 121), P(108 + lean * 0.5, 106 - up * 0.5), P(113 + lean, 92 - up)], [R(12.5), R(12.5), R(9)], M["coat"], g, sides=24)
    tube("shoulders", [P(111 + lean, 90 - up), P(111 + lean * 0.7, 97 - up)], [R(9), R(12.5)], M["coat"], g, sides=24)
    tube("skirt", [P(108, 110, 0.04), P(102, 120, 0.06), P(98, 128, 0.10), P(96, 133, 0.12)], [R(9), R(11), R(8.4), R(6.6)], M["coat"], g, sides=22,
         fold=0.14, folds=6, depth=1.1)
    tube("lap", [P(104, 120, -0.12), P(117, 119, -0.18), P(128, 119.5, -0.20)], [R(9.5), R(8.6), R(7.4)], M["coat"], g, sides=20)
    tube("placket", [P(121 + lean, 92 - up, -0.20), P(121.5 + lean * 0.5, 104, -0.30), P(118, 117, -0.34)], [R(1.3)] * 3, M["coatshade"], g, sides=8)
    for i, (c, r) in enumerate(((119.5, 96), (120, 103), (118.5, 110))):
        blob(f"button{i}", P(c + lean * (1 - i * 0.35), r - up, -0.38), R(1.2), R(1.2), R(1.2), M["dark"], g, sub=1)
    tube("collar", [P(108 + lean, 88 - up, -0.02), P(114 + lean, 91.5 - up, -0.16), P(120.5 + lean, 87.5 - up, -0.05)], [R(3.6), R(3.8), R(3.0)],
         M["coatshade"], g)

    # arms and what they hold
    shoulder = (109 + lean, 95 - up)
    if pose == "sip1":
        elbow, hand = (119, 109), (130, 97)
    elif pose == "sip2":
        elbow, hand = (123, 103), (130.5, 87)
    else:
        elbow, hand = (115, 111 - up * 0.5), (132, 107 - up * 0.5)          # also while feeding: the mug never leaves this hand
    tube("arm", [P(*shoulder, -0.30), P(*elbow, -0.42), P(*hand, -0.40)], [R(6.6), R(5.6), R(4.4)], M["coat"], g)
    tube("cuff", [P(hand[0] - 4, hand[1] + (hand[1] - elbow[1]) * -0.2, -0.40), P(hand[0] - 1.5, hand[1], -0.40)], [R(4.9)] * 2, M["coatshade"], g,
         smooth=False)
    blob("hand", P(hand[0] + 0.5, hand[1], -0.40), R(3.8), R(3.6), R(3.5), M["skin"], g)

    if pose.startswith("reach"):                             # the other arm reaches past the mug and lays a driftwood stick on the fire
        far = 1.0 if pose == "reach2" else 0.0
        el, h = (126 + far * 5, 100 + far), (141 + far * 9, 99 + far * 2)
        tube("fararm", [P(*shoulder, 0.16), P(*el, 0.06), P(*h, -0.02)], [R(5.8), R(5.0), R(3.9)], M["coat"], g)
        tube("farcuff", [P(h[0] - 4, h[1] - 0.4, -0.02), P(h[0] - 1.5, h[1], -0.02)], [R(4.4)] * 2, M["coatshade"], g, smooth=False)
        blob("farhand", P(h[0] + 0.5, h[1], -0.02), R(3.4), R(3.2), R(3.1), M["skin"], g)
        tube("stick", [P(h[0] - 5, h[1] - 3, -0.04), P(h[0] + 8, h[1] + 5, -0.06), P(h[0] + 19, h[1] + 15 - far * 3, -0.10)],
             [R(2.2), R(1.9), R(1.1)], M["bleached"], g, sides=8)
        tube("twig", [P(h[0] + 10, h[1] + 7, -0.06), P(h[0] + 16, h[1] + 3, -0.06)], [R(0.9), R(0.3)], M["drift"], g, sides=6)
    mug_at, tip = (hand[0] + 3.5, hand[1] - 1.5), {"sip1": 0.25, "sip2": 0.75}.get(pose, 0.0)
    mr = Matrix.Rotation(-tip, 3, "Y")
    c = P(*mug_at, -0.46)
    H = lambda x, z: c + mr @ Vector((R(x), 0, R(z)))
    tube("mug", [H(0, -4.6), H(0, 4.0)], [R(3.5), R(3.8)], M["mug"], g, sides=14)
    tube("rim", [H(0, 3.6), H(0, 5.0)], [R(3.9)] * 2, M["mugrim"], g, sides=14)
    tube("handle", [H(-3.2, 2.2), H(-5.8, 1.0), H(-5.6, -1.6), H(-3.0, -2.8)], [R(0.9)] * 4, M["mug"], g, sides=6)

    # the head, in its own frame: x the way the face points, y to the face's left, z up; in art pixels
    yaw = math.radians({"look1": -96.0, "look2": -163.0, "sip2": -24.0}.get(pose, -38.0))
    tilt = math.radians({"sip1": -4.0, "sip2": 9.0, "look1": 3.0, "look2": 7.0, "reach1": -7.0, "reach2": -11.0}.get(pose, 0.0))
    rot = Matrix.Rotation(yaw, 3, "Z") @ Matrix.Rotation(-tilt, 3, "Y")             # positive tilt: the chin lifts
    centre = P(114 + lean * 1.3, 75 - up - (1.0 if pose == "look2" else 0.0), -0.08)
    K = lambda x, y, z: centre + rot @ (Vector((R(x), R(y), R(z))) * 1.08)

    def ball(name, at, rx, ry, rz, m, sub=3, jitter=0.0, seed=0):
        blob(name, K(*at), R(rx), R(ry), R(rz), m, g, sub=sub, jitter=jitter, seed=seed, rot=rot)

    ball("head", (0, 0, 0), 8.0, 7.6, 8.6, M["skin"])
    ball("nose", (8.2, 0, -0.8), 2.7, 2.2, 2.3, M["nose"], sub=2)
    ball("ear", (-1.2, -7.4, -0.6), 1.9, 1.2, 2.5, M["nose"], sub=2)
    for s in (-1, 1):
        ball(f"eye{s}", (7.5, s * 3.1, 1.6), 1.2, 1.35, 1.6, M["dark"], sub=1)
        tube(f"brow{s}", [K(7.0, s * 1.4, 3.8), K(6.6, s * 5.2, 3.6)], [R(1.25), R(0.8)], M["beard"], g, sides=8)
        tube(f"tache{s}", [K(8.3, s * 0.8, -3.9), K(7.4, s * 4.0, -5.0), K(5.4, s * 5.8, -4.6)], [R(1.6), R(1.3), R(0.5)], M["beard"], g, sides=10)
        ball(f"side{s}", (1.6, s * 6.4, -4.4), 3.2, 2.2, 4.6, M["beard"], jitter=0.2, seed=4 + s)
        ball(f"tuft{s}", (-4.0, s * 5.6, 0.0), 2.6, 2.6, 3.6, M["beard"], sub=2, jitter=0.3, seed=9 + s)
    ball("chin", (4.6, 0, -8.0), 5.0, 6.2, 5.2, M["beard"], jitter=0.22, seed=2)
    ball("chintip", (5.2, 0, -12.2), 3.0, 3.6, 3.0, M["beard"], jitter=0.3, seed=3)
    # the knitted cap: a crown, a turned-up band and a bobble
    ball("cap", (-1.0, 0, 5.6), 8.6, 8.5, 6.6, M["cap"])
    ring = [K(-0.6 + 8.4 * math.cos(a), 8.3 * math.sin(a), 4.4 + 0.7 * math.cos(a)) for a in np.linspace(0, 2 * math.pi, 25)]
    tube("band", ring, [R(2.1)] * len(ring), M["capband"], g, sides=10)
    ball("bobble", (-3.4, 0, 12.6), 3.0, 3.0, 2.9, M["beard"], sub=3, jitter=0.35, seed=11)


def build_cat(pose: str, breath: float) -> None:
    """A cat curled on a blanket, head on its paws; breath -1..1 lifts the ribs; pose: an ear flicked, or the tail's end lifted."""
    g, d, size = "cat", 8.2, 1.12
    ground = ground_row(d) - 1.0
    # c, r are given about column 58 on the ground line (r negative is up) and scaled from there, then placed at column 58, against the back of the coat
    P = lambda c, r, dy=0.0: world(58 + (c - 58) * size, ground + r * size, d + dy)
    R = lambda n: px(n * size, d)
    tube("blanket", [P(36, 1.5, 0.05), P(58, 2.0, 0.0), P(84, 1.5, -0.02)], [R(3.6), R(3.8), R(3.2)], M["blanket"], g, sides=16, depth=3.2)
    tube("hem", [P(37, 3.0, -0.52), P(58, 3.8, -0.58), P(83, 2.8, -0.52)], [R(1.1)] * 3, M["stripe"], g, sides=8)
    k = 1.0 + 0.085 * breath
    blob("body", P(55, -9.5 * k), R(16.5), R(12), R(10.6 * k), M["fur"], g, sub=4)
    blob("haunch", P(46, -8.5 * (1 + 0.04 * breath), -0.10), R(10), R(10), R(9.2 * (1 + 0.04 * breath)), M["fur"], g)
    for i, c in enumerate((47.0, 54.0, 61.0)):                                        # tabby stripes over the back
        tube(f"stripe{i}", [P(c - 2, -19.6 * k + i * 0.5, -0.08), P(c, -16.5 * k, -0.33), P(c + 1, -11.5, -0.42)], [R(0.6), R(1.3), R(0.5)], M["furdark"],
             g, sides=8)
    blob("chest", P(66, -6.5, -0.18), R(7), R(8), R(6.4), M["chestwhite"], g)
    hx, hy = 73.0, -11.0
    blob("head", P(hx, hy, -0.30), R(8.6), R(8), R(7.8), M["fur"], g, sub=4)
    blob("muzzle", P(hx + 1.6, hy + 3.4, -0.45), R(4.4), R(3.2), R(3.0), M["furwhite"], g)
    blob("nose", P(hx + 2.0, hy + 1.8, -0.56), R(1.1), R(1.0), R(0.8), M["pink"], g, sub=2)
    for s in (-1, 1):
        tube(f"eye{s}", [P(hx + 1.6 + s * 4.6, hy - 0.6, -0.55), P(hx + 1.6 + s * 3.2, hy + 0.2, -0.57), P(hx + 1.6 + s * 1.9, hy - 0.4, -0.57)],
             [R(0.6)] * 3, M["dark"], g, sides=6)
        flick = pose == "ear" and s == 1
        tip = (hx + s * 7.6 + (5.5 if flick else 0.0), hy - (7.5 if flick else 13.5))
        base = (hx + s * 4.6, hy - 5.0)
        tube(f"ear{s}", [P(*base, -0.32), P((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2, -0.34), P(*tip, -0.34)], [R(3.8), R(2.4), R(0.25)],
             M["furdark"], g, sides=8, depth=0.55)
        tube(f"inner{s}", [P(base[0], base[1] - 0.6, -0.42), P((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2, -0.43)], [R(1.6), R(0.5)], M["pink"], g,
             sides=6, depth=0.3)
        for j, dr in enumerate((-0.6, 1.4)):
            tube(f"whisker{s}{j}", [P(hx + 1.6 + s * 3, hy + 3 + dr, -0.58), P(hx + 1.6 + s * 10.5, hy + 2.4 + dr * 2.2, -0.55)], [R(0.28), R(0.2)],
                 M["furwhite"], g, sides=4)
    blob("paw", P(70, -2.6, -0.42), R(5.4), R(4), R(2.8), M["furwhite"], g)
    blob("paw2", P(79, -2.4, -0.36), R(4.0), R(3.4), R(2.4), M["furwhite"], g)
    lift = {"tail1": 3.0}.get(pose, 0.0)
    tube("tail", [P(40, -6, -0.10), P(39, -2.0, -0.34), P(46, -0.6, -0.50), P(56, -0.8, -0.56), P(63, -1.8 - lift * 0.35, -0.57)],
         [R(4.2), R(3.8), R(3.4), R(3.0), R(2.6)], M["fur"], g)
    tube("tailtip", [P(62, -1.7 - lift * 0.3, -0.58), P(68, -2.4 - lift * 0.8, -0.59), P(71, -3.6 - lift * 1.25, -0.59)], [R(2.6), R(2.2), R(1.0)],
         M["furdark"], g)


# ------------------------------------------------------------------------------------------------ lights
def lights() -> None:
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
        return ob

    fire = world(FIRE_COL, ground_row(FIRE_D), FIRE_D)
    light("fire", "POINT", fire + Vector((0, -0.05, 0.55)), (1.0, 0.40, 0.06), 165.0, 0.30)
    light("fire_high", "POINT", fire + Vector((0, -0.25, 1.15)), (1.0, 0.48, 0.09), 80.0, 0.45)
    light("fire_front", "POINT", fire + Vector((-0.55, -0.9, 0.75)), (1.0, 0.56, 0.20), 24.0, 0.35)
    light("sky", "SUN", (0, 0, 20), (0.20, 0.72, 0.66), 0.55, rot=(math.radians(46), math.radians(36), 0))
    light("rim", "SUN", (0, 0, 20), (0.25, 0.85, 0.78), 1.1, rot=(math.radians(-60), math.radians(-34), 0))
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = lin((36, 104, 104))
    bg.inputs["Strength"].default_value = 0.75


def fill_lights(cat_objects, keeper_objects, far_objects) -> None:
    """Soft lights that reach one thing each: the cat is behind the keeper from the fire, and the face should read."""
    def one(name, loc, colour, energy, objects):
        la = bpy.data.lights.new(name, "POINT")
        la.color, la.energy, la.shadow_soft_size = colour, energy, 0.7
        ob = bpy.data.objects.new(name, la)
        ob.location = loc
        bpy.context.scene.collection.objects.link(ob)
        c = bpy.data.collections.new(name + "_receivers")
        for o in objects:                                  # not linked to the scene: that would show these objects in every layer
            c.objects.link(o)
        ob.light_linking.receiver_collection = c

    one("log_warm", world(96, 112, 7.4), (1.0, 0.60, 0.32), 16.0, [o for o in coll("static").objects if o.name.startswith(("seat", "stub"))])
    one("cat_warm", world(104, 112, 6.6), (1.0, 0.60, 0.28), 44.0, cat_objects)
    one("face_warm", world(152, 66, 7.6), (1.0, 0.62, 0.30), 9.0, keeper_objects)


def camera(samples: int) -> None:
    st.camera(samples)
    bpy.context.scene.camera.data.clip_end = 1000.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--only", default="", help="comma list of env,front,grass,depth,keeper,cat (default all); for quick looks")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    want = set(a.only.split(",")) if a.only else {"env", "front", "grass", "depth", "keeper", "cat"}
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials()
    for g in ("static", "front", "grass", "keeper", "cat"):
        coll(g)
    lit = {}                                                   # the fill lights' receivers: rebuilt objects are linked again

    def keeper(pose: str, breath: float) -> None:
        clear("keeper")
        build_keeper(pose, breath)
        link("face_warm", "keeper")

    def cat(pose: str, breath: float) -> None:
        clear("cat")
        build_cat(pose, breath)
        link("cat_warm", "cat")

    def link(light: str, group: str) -> None:
        if light in lit:
            for o in coll(group).objects:
                lit[light].objects.link(o)

    build_static()
    build_grass()
    build_keeper("idle", 0.0)
    build_cat("rest", 0.0)
    lights()
    fill_lights(list(coll("cat").objects), list(coll("keeper").objects), [])
    lit.update({n: bpy.data.collections[n + "_receivers"] for n in ("cat_warm", "face_warm")})
    camera(a.samples)
    tmp = os.path.join(a.out, "_pass.exr")
    print(f"BUILD {time.time() - t0:.1f}s objects={len(bpy.data.objects)}", flush=True)

    def save(name: str, rgba: np.ndarray) -> None:
        np.savez_compressed(os.path.join(a.out, name + ".tmp.npz"), rgba=rgba.astype(np.float16))
        os.replace(os.path.join(a.out, name + ".tmp.npz"), os.path.join(a.out, name + ".npz"))
        print(f"DONE {name} {time.time() - t0:.1f}s", flush=True)

    if "env" in want:
        st.show("static", "keeper", "cat")
        save("env", st.render(tmp))
    if "front" in want:
        st.show("front")
        save("front", st.render(tmp))
    if "grass" in want:
        st.show("grass")
        save("grass", st.render(tmp))
    st.show("static", "keeper", "cat")
    if "cat" in want:
        for pose in CAT_POSES:
            for j in range(CAT_PHASES):
                cat(pose, math.sin(2 * math.pi * j / CAT_PHASES))
                save(f"cat-{pose}-{j:02d}", st.render(tmp))
        cat("rest", 0.0)
    if "keeper" in want:
        for pose in POSES:
            for k in range(BREATHS):
                keeper(pose, math.sin(2 * math.pi * k / BREATHS))
                save(f"keeper-{pose}-{k}", st.render(tmp))
        keeper("idle", 0.0)
    if "depth" in want:                                     # last: it replaces every material
        dm = st.depth_material()
        bpy.context.view_layer.material_override = dm
        z = st.render(tmp)
        np.savez_compressed(os.path.join(a.out, "depth.npz"), z=np.where(z[..., 3] > 0.5, z[..., 0], np.inf).astype(np.float32))
        print(f"DONE depth {time.time() - t0:.1f}s", flush=True)
    if os.path.exists(tmp):
        os.remove(tmp)
    print(f"DONE all {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
