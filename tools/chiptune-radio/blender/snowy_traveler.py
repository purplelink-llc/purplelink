"""Blender scene for the snowy-traveler loop: a hooded traveler on a log beside a campfire, a sleeping dog, snow, pines and mountains.

    Blender -b --factory-startup --python blender/snowy_traveler.py -- --out DIR [--samples 32] [--only env,front]

The camera never moves, so this renders still layers, not frames: `env` (everything that stands still, with the characters in their rest pose),
`front` (the near stones, drawn over the flame), `pines` (the framing trees, which scenepack.py sways), and one image per character pose.
scenepack.py composes them with the flame and the snow into the loop. No downloaded assets: every mesh and material is made here.

Coordinates: everything is placed in art pixels (320x180) and a distance in metres; world() turns that into Blender space. The camera is
level at CAM_H, looking along +Y, with the horizon on art row HORIZON.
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

F, CAM_H, HORIZON = 450.0, 1.4, 70.0
FIRE_COL, FIRE_D = 122.0, 9.0
SCARF_PHASES, DOG_PHASES = 8, 12
POSES = ("idle", "tilt1", "tilt2", "reach1", "reach2")


def world(col: float, row: float, d: float) -> Vector:
    return Vector(((col - 160.0) * d / F, d, CAM_H + (HORIZON - row) * d / F))


def ground_row(d: float) -> float:
    return HORIZON + F * CAM_H / d


def px(n: float, d: float) -> float:
    return n * d / F


# ------------------------------------------------------------------------------------------------ materials
def lin(c) -> tuple:
    return tuple((v / 255.0 / 12.92) if v / 255.0 <= 0.04045 else (((v / 255.0 + 0.055) / 1.055) ** 2.4) for v in c) + (1.0,)


def mat(name: str, rgb, rough: float = 0.85, emit=None, strength: float = 0.0, mottle: float = 0.0, scale: float = 6.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = lin(rgb)
    bsdf.inputs["Roughness"].default_value = rough
    for k in ("Specular IOR Level", "Specular"):
        if k in bsdf.inputs:
            bsdf.inputs[k].default_value = 0.15
            break
    if mottle:
        tc = nt.nodes.new("ShaderNodeNewGeometry")
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = scale
        nt.links.new(tc.outputs["Position"], tex.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.35
        ramp.color_ramp.elements[0].color = lin([max(0, v * (1 - mottle)) for v in rgb])
        ramp.color_ramp.elements[1].position = 0.65
        ramp.color_ramp.elements[1].color = lin([min(255, v * (1 + mottle * 0.6)) for v in rgb])
        nt.links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    if emit is not None:
        bsdf.inputs["Emission Color"].default_value = lin(emit)
        bsdf.inputs["Emission Strength"].default_value = strength
    return m


M: dict = {}


def materials() -> None:
    M.update(
        snow=mat("snow", (132, 156, 212), 0.8, mottle=0.05, scale=2.5),
        cap=mat("cap", (146, 170, 218), 0.85),
        needle=mat("needle", (26, 54, 58), 0.95, mottle=0.3, scale=9),
        needle_far=mat("needle_far", (30, 52, 80), 1.0),
        trunk=mat("trunk", (52, 34, 28), 0.95),
        rock=mat("rock", (58, 72, 112), 0.95, mottle=0.25, scale=0.09),
        rocksnow=mat("rocksnow", (150, 170, 215), 0.9, mottle=0.1, scale=0.2),
        bark=mat("bark", (96, 58, 36), 0.95, mottle=0.4, scale=22),
        cut=mat("cut", (176, 128, 80), 0.9, mottle=0.25, scale=30),
        stone=mat("stone", (110, 104, 112), 0.9, mottle=0.3, scale=14),
        char=mat("char", (40, 24, 20), 0.9, emit=(255, 90, 20), strength=0.5),
        frontlog=mat("frontlog", (34, 20, 18), 1.0, emit=(255, 80, 16), strength=0.06, mottle=0.5, scale=25),
        ember=mat("ember", (80, 30, 10), 0.9, emit=(255, 110, 20), strength=5.0, mottle=0.6, scale=18),
        cloak=mat("cloak", (152, 40, 48), 0.9, mottle=0.12, scale=12),
        hoodin=mat("hoodin", (48, 16, 24), 1.0),
        skin=mat("skin", (176, 112, 88), 0.9),
        hair=mat("hair", (58, 32, 22), 0.9),
        scarf=mat("scarf", (224, 164, 46), 0.9),
        tunic=mat("tunic", (44, 92, 100), 0.9),
        trouser=mat("trouser", (48, 44, 66), 0.9),
        boot=mat("boot", (80, 48, 30), 0.8),
        mitten=mat("mitten", (188, 140, 84), 0.9),
        fur=mat("fur", (214, 122, 58), 0.95, mottle=0.14, scale=26),
        cream=mat("cream", (240, 214, 170), 0.95),
        ear=mat("ear", (84, 50, 34), 0.95),
        dark=mat("dark", (22, 14, 16), 0.6),
        pack=mat("pack", (98, 78, 50), 0.9, mottle=0.2, scale=16),
        roll=mat("roll", (60, 106, 92), 0.9),
    )


# ------------------------------------------------------------------------------------------------ meshes
COLL: dict = {}


def coll(name: str):
    if name not in COLL:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
        COLL[name] = c
    return COLL[name]


def mesh(name: str, verts, faces, m, group: str, smooth: bool = True, mats=None, index=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    for x in (mats or [m]):
        me.materials.append(x)
    if index is not None:
        me.polygons.foreach_set("material_index", index)
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    ob = bpy.data.objects.new(name, me)
    coll(group).objects.link(ob)
    return ob


def tube(name: str, pts, radii, m, group: str, sides: int = 14, fold: float = 0.0, folds: int = 7, depth: float = 1.0, smooth: bool = True):
    """A closed tube through pts (world space) with a radius at each; `fold` ripples the cross-section, `depth` flattens it along Y."""
    pts = [Vector(p) for p in pts]
    verts, faces = [], []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        ref = Vector((0, 1, 0)) if abs(t.y) < 0.9 else Vector((1, 0, 0))
        a = t.cross(ref).normalized()
        b = t.cross(a).normalized()
        for k in range(sides):
            th = 2 * math.pi * k / sides
            r = radii[i] * (1 + fold * (i / (len(pts) - 1)) * math.sin(folds * th + i * 0.7))
            off = a * math.cos(th) * r + b * math.sin(th) * r
            off.y *= depth
            verts.append(p + off)
    for i in range(len(pts) - 1):
        for k in range(sides):
            q = i * sides + k
            r = i * sides + (k + 1) % sides
            faces.append((q, r, r + sides, q + sides))
    faces.append(tuple(range(sides))[::-1])
    faces.append(tuple(range((len(pts) - 1) * sides, len(pts) * sides)))
    return mesh(name, verts, faces, m, group, smooth)


def blob(name: str, centre, rx: float, ry: float, rz: float, m, group: str, sub: int = 3, jitter: float = 0.0, seed: int = 0, rot=None):
    """An ellipsoid (icosphere), optionally lumpy."""
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
    rng = random.Random(seed)
    off = Vector((rng.uniform(0, 50), rng.uniform(0, 50), rng.uniform(0, 50)))
    R = rot or Matrix.Identity(3)
    for v in bm.verts:
        k = 1.0 + (jitter * bnoise.noise(v.co * 1.7 + off) if jitter else 0.0)
        v.co = R @ Vector((v.co.x * rx * k, v.co.y * ry * k, v.co.z * rz * k))
        v.co += Vector(centre)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    if not jitter:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    ob = bpy.data.objects.new(name, me)
    coll(group).objects.link(ob)
    return ob


def pine(name: str, col: float, d: float, height_px: float, width_px: float, group: str, seed: int, needle=None, cap=None, tiers: int = 7,
         base_row: float | None = None):
    """A layered pine: jagged drooping skirts, each with a smaller cap of snow resting on it."""
    rng = random.Random(seed)
    base = world(col, ground_row(d) if base_row is None else base_row, d)
    h, w = px(height_px, d), px(width_px, d) / 2
    needle, cap = needle or M["needle"], cap or M["cap"]
    tube(name + "t", [base, base + Vector((0, 0, h * 0.5))], [w * 0.14, w * 0.08], M["trunk"], group, sides=7)
    spikes = 13
    for i in range(tiers):
        u = i / tiers
        z = h * (0.14 + 0.74 * u)
        r = w * (1.0 - 0.80 * u) * rng.uniform(0.9, 1.08)
        th = h * (0.30 - 0.12 * u)
        twist = rng.uniform(0, 6.3)
        for part, (rs, lift, m) in enumerate(((1.0, 0.0, needle), (0.74, th * 0.17, cap))):
            verts = [base + Vector((0, 0, z + th + lift))]
            for k in range(spikes * 2):
                a = twist + math.pi * k / spikes
                rr = r * rs * ((1.0 if k % 2 == 0 else 0.64) * rng.uniform(0.86, 1.1))
                droop = (-th * 0.20 if k % 2 == 0 else th * 0.10) + lift
                verts.append(base + Vector((math.cos(a) * rr, math.sin(a) * rr * 0.8, z + droop + (th * 0.14 if part else 0.0))))
            faces = [(0, 1 + k, 1 + (k + 1) % (spikes * 2)) for k in range(spikes * 2)]
            mesh(f"{name}{i}{part}", verts, faces, m, group, smooth=False)


def ridge(name: str, d: float, peaks, base_row: float, seed: int):
    """A mountain range: a jagged face from the ground up to a skyline given as (col, row) points, snow on the high parts."""
    rng = random.Random(seed)
    cols = np.arange(-60, 381, 4.0)
    top = np.interp(cols, [p[0] for p in peaks], [p[1] for p in peaks])
    top = top + np.array([2.6 * bnoise.noise(Vector((c * 0.07, seed, 0.3))) + rng.uniform(-0.7, 0.7) for c in cols])
    levels = 12
    verts, faces, index = [], [], []
    for j in range(levels + 1):
        u = j / levels
        for i, c in enumerate(cols):
            row = base_row + (top[i] - base_row) * u
            bump = bnoise.noise(Vector((c * 0.045 + u * 1.3, u * 4.0, seed * 1.7))) * d * 0.075
            verts.append(world(c + 5 * bnoise.noise(Vector((c * 0.1, u * 5, seed))), row, d + bump - u * d * 0.03))
    n = len(cols)
    for j in range(levels):
        for i in range(n - 1):
            a = j * n + i
            for tri, cidx in (((a, a + 1, a + n), i), ((a + 1, a + n + 1, a + n), i + 1)):
                faces.append(tri)
                u = (j + 0.6) / levels
                snowline = 0.62 + 0.30 * bnoise.noise(Vector((cols[cidx] * 0.11, u * 2.5, seed * 3.1))) + 0.22 * bnoise.noise(Vector((cols[cidx] * 0.4, u * 9, seed)))
                index.append(1 if u > snowline else 0)
    mesh(name, verts, faces, M["rock"], "static", smooth=False, mats=[M["rock"], M["rocksnow"]], index=index)


# ------------------------------------------------------------------------------------------------ the still world
def build_static() -> None:
    fire = world(FIRE_COL, ground_row(FIRE_D), FIRE_D)
    # snow field, flat round the fire and the seat, rolling further out
    xs = np.concatenate([np.linspace(-60, -9, 30), np.linspace(-8, 8, 140), np.linspace(9, 60, 30)])
    ys = np.concatenate([np.linspace(3, 14, 110), np.linspace(14.3, 40, 70), np.linspace(42, 190, 40)])
    verts = []
    for y in ys:
        for x in xs:
            far = min(1.0, max(0.0, (math.hypot(x - 0.6, y - 9.0) - 1.6) / 4.0))
            z = far * (0.20 * bnoise.noise(Vector((x * 0.45, y * 0.45, 3.0))) + 0.05 * bnoise.noise(Vector((x * 1.7, y * 1.7, 9.0))))
            z += 0.014 * bnoise.noise(Vector((x * 3.5, y * 3.5, 1.0)))
            if y > 25:
                z += min(1.0, (y - 25) / 40) * 0.7 * bnoise.noise(Vector((x * 0.06, y * 0.06, 5.0)))
            verts.append((x, y, z))
    nx = len(xs)
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(len(ys) - 1) for i in range(nx - 1)]
    mesh("ground", verts, faces, M["snow"], "static")

    ridge("range_far", 210.0, [(-60, 58), (-10, 46), (30, 60), (78, 30), (112, 55), (138, 48), (176, 62), (214, 34), (236, 46), (262, 28), (300, 52), (340, 40), (380, 56)], 76, 3)
    ridge("range_near", 130.0, [(-60, 60), (0, 66), (40, 56), (80, 70), (130, 66), (170, 72), (220, 62), (260, 70), (320, 58), (380, 66)], 80, 8)

    rng = random.Random(12)
    for i in range(150):                                   # the far forest: a ragged band along the horizon
        d = rng.uniform(34, 75)
        col = rng.uniform(-20, 340)
        hpx = rng.uniform(6.0, 10.5) * F / d * (1.25 if abs(col - 160) > 95 else 0.62) * 0.3
        pine(f"far{i}", col, d, hpx, hpx * 0.48, "static", 100 + i, needle=M["needle_far"], tiers=4)
    for i, (col, d, h, w) in enumerate((                    # mid-distance trees framing the clearing: (col, distance, height, width in art px)
            (12, 15, 132, 58), (46, 19, 96, 44), (70, 24, 62, 30), (-4, 20, 118, 52), (30, 27, 66, 30), (92, 31, 36, 18),
            (306, 14, 146, 62), (275, 18, 108, 46), (250, 25, 60, 28), (322, 19, 120, 52), (292, 28, 66, 30), (232, 33, 34, 17))):
        pine(f"mid{i}", col, d, h, w, "static", 40 + i)
    pine("near_l", 2, 8.6, 176, 70, "pines", 7, tiers=9)
    pine("near_r", 318, 8.2, 150, 62, "pines", 9, tiers=8)

    for i, (col, row, d, r) in enumerate(((66, 150, 7.6, 9), (250, 166, 6.6, 12), (40, 164, 6.7, 14), (286, 152, 7.6, 8))):   # snow hummocks
        blob(f"hump{i}", world(col, row + 3, d), px(r * 2.2, d), px(r * 1.4, d), px(r * 0.7, d), M["snow"], "static", sub=4, jitter=0.18, seed=i)
    for i, (col, d) in enumerate(((84, 10.6), (262, 10.4), (148, 12.5))):      # half-buried rocks
        blob(f"boulder{i}", world(col, ground_row(d) + 1, d), px(9, d), px(8, d), px(6, d), M["stone"], "static", sub=2, jitter=0.45, seed=20 + i)
        blob(f"boulcap{i}", world(col, ground_row(d) - 4, d), px(8, d), px(7, d), px(2.6, d), M["cap"], "static", sub=2, jitter=0.3, seed=30 + i)

    # the fire pit: stones, crossed logs, a bed of coals
    for k in range(13):
        a = 2 * math.pi * (k + 0.35) / 13
        c = fire + Vector((math.cos(a) * px(31, FIRE_D), math.sin(a) * 0.50, 0.055))
        blob(f"stone{k}", c, px(rng.uniform(6.0, 8.0), FIRE_D), 0.12, rng.uniform(0.085, 0.12), M["stone"], "front" if math.sin(a) < -0.2 else "static",
             sub=2, jitter=0.35, seed=60 + k)
    for k, (c0, r0, dy0, c1, r1, dy1) in enumerate(((95, 141, -0.20, 138, 122, 0.05), (150, 141, -0.12, 108, 121, 0.10), (104, 134, 0.25, 142, 138, -0.25),
                                                    (146, 133, 0.25, 100, 140, -0.22), (122, 142, -0.35, 124, 118, 0.12))):
        a = world(c0, r0, FIRE_D + dy0)
        b = world(c1, r1, FIRE_D + dy1)
        tube(f"firelog{k}", [a, a.lerp(b, 0.5), b], [0.075, 0.07, 0.06], M["char"], "static", sides=9, smooth=False)
    for k, (c0, r0, c1, r1) in enumerate(((96, 144, 134, 129), (150, 143, 112, 130))):      # these two cross in front of the flame
        a, b = world(c0, r0, FIRE_D - 0.42 - 0.03 * k), world(c1, r1, FIRE_D - 0.30)
        tube(f"frontlog{k}", [a, a.lerp(b, 0.5), b], [0.085, 0.078, 0.064], M["frontlog"], "front", sides=10, smooth=False)
        tube(f"frontend{k}", [a, a + (a - b).normalized() * 0.012], [0.066] * 2, M["ember"], "front", sides=10, smooth=False)
    blob("coals", fire + Vector((0, 0, 0.02)), px(24, FIRE_D), 0.34, 0.07, M["ember"], "static", sub=3, jitter=0.4, seed=5)

    # the log the traveler sits on, its cut end towards the fire
    d = 9.15
    a, b = world(181, 133, d - 0.12), world(234, 131, d + 0.22)
    tube("seat", [a, a.lerp(b, 0.33), a.lerp(b, 0.66), b], [px(10.5, d), px(10, d), px(10.2, d), px(9.6, d)], M["bark"], "static", sides=16, fold=0.04, folds=11)
    axis = (a - b).normalized()
    for k, (rad, m) in enumerate(((0.92, M["cut"]), (0.55, M["bark"]), (0.45, M["cut"]))):
        tube(f"seatend{k}", [a, a + axis * (0.006 + 0.006 * k)], [px(10.5, d) * rad] * 2, m, "static", sides=16, smooth=False)
    tube("seatsnow", [world(214, 122, 9.3), world(224, 121.5, 9.35), world(233, 122.5, 9.4)], [px(2.6, d), px(3.0, d), px(2.0, d)], M["cap"], "static", sides=8)

    # a pack and bedroll leaning on the far end of the log
    blob("pack", world(233, 134, 9.7), px(11, 9.7), px(9, 9.7), px(13, 9.7), M["pack"], "static", sub=3, jitter=0.12, seed=3)
    tube("bedroll", [world(223, 119, 9.55), world(244, 120, 9.75)], [px(5, 9.6)] * 2, M["roll"], "static", sides=12)


# ------------------------------------------------------------------------------------------------ the characters
def build_traveler(pose: str, phase: float) -> None:
    g = "traveler"
    d = 9.1
    P = lambda c, r, dy=0.0: world(c, r, d + dy)
    R = lambda n: px(n, d)
    lean = {"reach1": 3.0, "reach2": 6.0}.get(pose, 0.0)
    # legs, the near one a little forward
    for k, (dy, hip, knee, foot) in enumerate(((0.16, (196, 120), (172, 117), (168, 142)), (-0.20, (194, 122), (165, 120), (158, 144)))):
        tube(f"leg{k}", [P(*hip, dy), P((hip[0] + knee[0]) / 2, (hip[1] + knee[1]) / 2 - 1, dy), P(*knee, dy), P(knee[0] - 2, knee[1] + 9, dy), P(*foot, dy)],
             [R(7.5), R(7), R(6.2), R(5), R(4.4)], M["trouser"], g)
        tube(f"boot{k}", [P(foot[0] + 1, foot[1] - 7, dy), P(foot[0], foot[1] - 1, dy), P(foot[0] - 8, foot[1] + 0.5, dy - 0.03)], [R(5), R(5.2), R(3.6)], M["boot"], g)
    # body: a tunic under a cloak that falls behind the log to the snow
    tube("torso", [P(197, 119), P(194 - lean * 0.5, 105), P(189 - lean, 91)], [R(11), R(10.5), R(8)], M["tunic"], g)
    tube("belt", [P(196, 113, -0.02), P(195, 109, -0.02)], [R(11.2)] * 2, M["boot"], g)
    w1, w2 = math.sin(2 * math.pi * phase), math.sin(2 * math.pi * phase - 1.6)          # the wind lifting the back edge of the cloak
    tube("cloak", [P(188 - lean, 82), P(195 - lean, 90, 0.03), P(202 - lean * 0.6, 102, 0.05), P(207 - lean * 0.3 + 0.8 * w1, 116, 0.08),
                   P(212 + 2.6 * w1, 130 - 1.2 * w1, 0.12), P(217 + 4.2 * w2, 143 - 2.6 * max(0.0, w2), 0.14)],
         [R(6), R(11), R(12.5), R(13), R(13), R(16)], M["cloak"], g, sides=28, fold=0.17, folds=8, depth=1.15)
    tube("mantle", [P(187 - lean, 83), P(190 - lean, 91), P(194 - lean, 99)], [R(7), R(14), R(15.5)], M["cloak"], g, sides=24, fold=0.06, depth=1.0)
    # arm and stick towards the fire
    ex = {"reach1": 6.0, "reach2": 13.0}.get(pose, 0.0)
    shoulder, elbow, hand = (188 - lean, 93), (178 - lean - ex * 0.5, 108 - ex * 0.25), (163 - ex, 104 + ex * 0.2)
    tube("arm", [P(*shoulder, -0.26), P(*elbow, -0.34), P(*hand, -0.30)], [R(6.2), R(5.4), R(4.2)], M["cloak"], g)
    tube("cuff", [P(hand[0] + 3.5, hand[1] + 0.8, -0.30), P(hand[0] + 1, hand[1] + 0.2, -0.30)], [R(4.8)] * 2, M["scarf"], g, smooth=False)
    blob("mitten", P(hand[0] - 2.5, hand[1], -0.30), R(4.4), R(4), R(3.6), M["mitten"], g)
    tube("stick", [P(hand[0] + 3, hand[1] - 1.5, -0.30), P(hand[0] - 12, hand[1] + 9, -0.28), P(hand[0] - 26, hand[1] + 21 - ex * 0.25, -0.22)],
         [R(1.3), R(1.1), R(0.8)], M["bark"], g, sides=8)
    # head in a deep hood, turned a little towards the camera
    tilt = {"tilt1": math.radians(12), "tilt2": math.radians(24), "reach1": math.radians(-4), "reach2": math.radians(-8)}.get(pose, 0.0)
    neck = P(187 - lean, 87)
    rot = Matrix.Rotation(-tilt, 3, "Y")                                  # positive: the head tips back to look up at the sky

    def H(c, r, dy=0.0):
        return neck + rot @ (P(c - lean, r, dy) - neck)

    fwd = rot @ Vector((-0.82, -0.56, -0.12)).normalized()
    blob("head", H(183, 76), R(7.6), R(7.4), R(8.2), M["skin"], g)
    blob("nose", H(176.4, 77.3, -0.09), R(1.3), R(1.3), R(1.2), M["skin"], g, sub=2)
    blob("eye", H(177.6, 74.6, -0.13), R(1.5), R(1.5), R(1.5), M["dark"], g, sub=1)
    blob("fringe", H(183.5, 70.5, -0.05), R(6.8), R(7), R(3.6), M["hair"], g, sub=2)
    centre = H(184.6, 74.5, 0.01)
    import bmesh
    for name, rad, m in (("hood", 11.6, M["cloak"]), ("hoodin", 10.6, M["hoodin"])):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=4, radius=1.0)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_center_median().normalized().dot(fwd) > 0.52], context="FACES")
        back = rot @ Vector((0.85, 0.0, 0.5)).normalized()
        for v in bm.verts:
            n = v.co.normalized()
            point = max(0.0, n.dot(back)) ** 5 * 0.55                     # the hood's peak
            v.co = centre + n * R(rad) * (1.0 + point)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(m)
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        coll(g).objects.link(bpy.data.objects.new(name, me))
    # scarf: a wrap and two loose ends lifting in the wind
    tube("wrap", [P(192 - lean, 86, -0.02), P(186 - lean, 89, -0.10), P(180 - lean, 87.5, -0.02)], [R(3.6), R(4.6), R(3.2)], M["scarf"], g)
    for k, (dy, length, r0) in enumerate(((-0.24, 34.0, 3.4), (0.20, 26.0, 2.8))):
        pts, rad = [], []
        for i in range(9):
            u = i / 8.0
            wave = math.sin(2 * math.pi * (phase - u * 0.9 + k * 0.3))
            pts.append(P(191 - lean + length * u, 89 + 9 * u * u + 4.2 * wave * u, dy + 0.02 * math.cos(2 * math.pi * phase) * u))
            rad.append(R(r0 * (1 - 0.45 * u)))
        tube(f"tail{k}", pts, rad, M["scarf"], g, sides=10, depth=0.4)


def build_dog(breath: float) -> None:
    """A dog curled on the snow, head on its paws; breath -1..1 lifts the ribs."""
    g = "dog"
    d = 8.3
    P = lambda c, r, dy=0.0: world(249 + (c - 249) * 1.12, ground_row(d) + 1 + (r - ground_row(d) - 1) * 1.14, d + dy)
    R = lambda n: px(n * 1.13, d)
    ground = ground_row(d) + 1
    k = 1.0 + 0.085 * breath
    body_h = 12.0 * k
    blob("body", P(249, ground - body_h + 2), R(20), R(15), R(body_h), M["fur"], g, sub=4)
    blob("haunch", P(262, ground - 10 * (1 + 0.03 * breath), -0.08), R(12), R(12), R(10.5 * (1 + 0.03 * breath)), M["fur"], g)
    blob("chest", P(236, ground - 8 * (1 + 0.04 * breath), -0.06), R(10), R(11), R(8.5 * (1 + 0.04 * breath)), M["fur"], g)
    blob("head", P(228, ground - 10.5, -0.22), R(9), R(8.5), R(8), M["fur"], g)
    tube("muzzle", [P(225, ground - 8, -0.27), P(215, ground - 5.5, -0.30)], [R(4.6), R(3.0)], M["cream"], g)
    blob("nose", P(213.6, ground - 6.6, -0.32), R(2.1), R(2.1), R(1.9), M["dark"], g, sub=2)
    tube("eye", [P(224.5, ground - 12.4, -0.43), P(221.5, ground - 11.6, -0.43)], [R(0.7)] * 2, M["dark"], g, sides=6)
    tube("ear0", [P(230, ground - 17.5, -0.32), P(234.5, ground - 15, -0.36), P(236.5, ground - 9, -0.38)], [R(2.6), R(3.6), R(1.2)], M["ear"], g, depth=0.55)
    tube("ear1", [P(224, ground - 17.5, -0.10), P(222, ground - 22, -0.10)], [R(3.2), R(0.6)], M["ear"], g, depth=0.6)
    for i, (c0, c1, dy) in enumerate(((236, 214, -0.34), (240, 222, -0.10))):
        tube(f"paw{i}", [P(c0, ground - 3.5, dy), P(c1 + 4, ground - 2.6, dy), P(c1, ground - 2.6, dy)], [R(3.4), R(2.8), R(3.0)], M["cream" if i == 0 else "fur"], g)
    tube("tail", [P(270, ground - 9, -0.10), P(272, ground - 3.5, -0.28), P(262, ground - 1.8, -0.40), P(248, ground - 2.4, -0.45), P(238, ground - 4, -0.45)],
         [R(4.5), R(4.6), R(4.4), R(3.8), R(1.6)], M["fur"], g)
    tube("tailtip", [P(243, ground - 3.2, -0.47), P(236.5, ground - 4.6, -0.47)], [R(3.4), R(1.0)], M["cream"], g)


def clear(group: str) -> None:
    for ob in list(coll(group).objects):
        me = ob.data
        bpy.data.objects.remove(ob)
        if me.users == 0:
            bpy.data.meshes.remove(me)


# ------------------------------------------------------------------------------------------------ lights, camera, render
def lights() -> None:
    def light(name, kind, loc, colour, energy, radius=None, rot=None):
        la = bpy.data.lights.new(name, kind)
        la.color, la.energy = colour, energy
        if radius is not None:
            la.shadow_soft_size = radius
        ob = bpy.data.objects.new(name, la)
        ob.location = loc
        if rot:
            ob.rotation_euler = rot
        bpy.context.scene.collection.objects.link(ob)
        return ob

    fire = world(FIRE_COL, ground_row(FIRE_D), FIRE_D)
    light("fire", "POINT", fire + Vector((0, -0.05, 0.55)), (1.0, 0.37, 0.05), 175.0, 0.30)
    light("fire_high", "POINT", fire + Vector((0, -0.25, 1.15)), (1.0, 0.44, 0.08), 80.0, 0.45)
    light("fire_front", "POINT", fire + Vector((0.55, -0.9, 0.75)), (1.0, 0.52, 0.18), 22.0, 0.35)
    light("moon", "SUN", (0, 0, 20), (0.34, 0.50, 1.0), 0.85, rot=(math.radians(48), math.radians(-38), 0))
    light("rim", "SUN", (0, 0, 20), (0.35, 0.55, 1.0), 0.9, rot=(math.radians(-58), math.radians(30), 0))
    trees = bpy.data.collections.new("warm_receivers")            # firelight that reaches the framing trees and not the snow
    bpy.context.scene.collection.children.link(trees)
    for ob in list(coll("pines").objects) + [o for o in coll("static").objects if o.name.startswith("mid")]:
        trees.objects.link(ob)
    for name, col, d, energy in (("warm_l", 62, 9.0, 280.0), ("warm_r", 262, 8.7, 300.0), ("warm_ml", 70, 15.0, 420.0), ("warm_mr", 250, 15.0, 420.0)):
        ob = light(name, "POINT", world(col, ground_row(d) - 40, d), (1.0, 0.46, 0.10), energy, 0.8)
        ob.light_linking.receiver_collection = trees
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = lin((60, 88, 160))
    bg.inputs["Strength"].default_value = 0.75


def camera(samples: int) -> None:
    scn = bpy.context.scene
    cam = bpy.data.cameras.new("cam")
    cam.sensor_width, cam.lens = 36.0, 36.0 * F / 320.0
    cam.shift_y = (HORIZON - 90.0) / 320.0
    cam.clip_end = 1000.0
    ob = bpy.data.objects.new("cam", cam)
    ob.location = (0, 0, CAM_H)
    ob.rotation_euler = (math.pi / 2, 0, 0)
    scn.collection.objects.link(ob)
    scn.camera = ob
    r = scn.render
    r.engine = "BLENDER_EEVEE"
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1280, 720, 100
    r.film_transparent = True
    scn.view_settings.view_transform = "Standard"
    scn.view_settings.look = "None"
    e = scn.eevee
    e.taa_render_samples = samples
    for k, v in (("use_raytracing", True), ("use_shadows", True), ("use_gtao", True)):
        if hasattr(e, k):
            setattr(e, k, v)
    s = r.image_settings
    if hasattr(s, "media_type"):
        try:
            s.media_type = "MULTI_LAYER_IMAGE"
        except Exception:
            pass
    s.file_format = "OPEN_EXR_MULTILAYER"
    s.color_depth = "32"
    s.exr_codec = "ZIP"


def read_exr(path: str) -> np.ndarray:
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise RuntimeError(f"cannot open {path}")
    sp = inp.spec()
    data = np.asarray(inp.read_image(0, 0, 0, sp.nchannels, "float")).reshape(sp.height, sp.width, sp.nchannels)
    names = list(sp.channelnames)
    inp.close()
    order = [next(i for i, n in enumerate(names) if n.endswith("." + c) or n == c) for c in "RGBA"]
    return data[:, :, order]


def render(tmp: str) -> np.ndarray:
    bpy.context.scene.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    return read_exr(tmp)


def show(*groups: str) -> None:
    for name, c in COLL.items():
        c.hide_render = name not in groups


def depth_material():
    m = bpy.data.materials.new("depth_pass")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    cd = nt.nodes.new("ShaderNodeCameraData")
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(cd.outputs["View Z Depth"], em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--only", default="", help="comma list of env,front,pines,depth,traveler,dog (default all); for quick looks")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    want = set(a.only.split(",")) if a.only else {"env", "front", "pines", "depth", "traveler", "dog"}
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials()
    for g in ("static", "front", "pines", "traveler", "dog"):
        coll(g)
    build_static()
    build_traveler("idle", 0.0)
    build_dog(0.0)
    lights()
    camera(a.samples)
    tmp = os.path.join(a.out, "_pass.exr")
    print(f"BUILD {time.time() - t0:.1f}s objects={len(bpy.data.objects)}", flush=True)

    def save(name: str, rgba: np.ndarray) -> None:
        np.savez_compressed(os.path.join(a.out, name + ".tmp.npz"), rgba=rgba.astype(np.float16))
        os.replace(os.path.join(a.out, name + ".tmp.npz"), os.path.join(a.out, name + ".npz"))
        print(f"DONE {name} {time.time() - t0:.1f}s", flush=True)

    if "env" in want:
        show("static", "traveler", "dog")
        save("env", render(tmp))
    if "front" in want:
        show("front")
        save("front", render(tmp))
    if "pines" in want:
        show("pines")
        save("pines", render(tmp))
    if "dog" in want:
        show("static", "traveler", "dog")
        for j in range(DOG_PHASES):
            clear("dog")
            build_dog(math.sin(2 * math.pi * j / DOG_PHASES))
            save(f"dog{j:02d}", render(tmp))
        clear("dog")
        build_dog(0.0)
    if "traveler" in want:
        show("static", "traveler", "dog")
        for pose in POSES:
            for k in range(SCARF_PHASES):
                clear("traveler")
                build_traveler(pose, k / SCARF_PHASES)
                save(f"traveler-{pose}-{k}", render(tmp))
        clear("traveler")
        build_traveler("idle", 0.0)
    if "depth" in want:                                     # last: it replaces every material
        show("static", "traveler", "dog")
        dm = depth_material()
        bpy.context.view_layer.material_override = dm
        z = render(tmp)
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
