"""Blender scene for the desert-camp stills: a traveller resting beside a large fire on sand, a camel lying down by it, a sandstone wall
to one side. Sky, stars and the far mesa are drawn by desertpack.py.

    Blender -b --factory-startup --python blender/desert_camp.py -- --comp a|b --out DIR [--samples 32]

Writes `env` (wall, sand, characters), `front` (the fire stones and logs that cross the flame) and `depth`. Coordinates and helpers are
snowy_traveler.py's; the fire and its stones are rain_musician.py's.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, noise as bnoise

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))     # for desertcomps.py and rainpose.py
import desertcomps  # noqa: E402
import desertpose  # noqa: E402
import snowy_traveler as st  # noqa: E402

st.HORIZON = desertcomps.HORIZON                 # before rain_musician is imported: it takes a copy of it
import rain_musician as rm  # noqa: E402
from snowy_traveler import blob, coll, mat, mesh, px, tube, world  # noqa: E402

M = st.M
ground_row = rm.ground_row
YAW = math.radians(52)                            # heads turned from profile towards the viewer
NO_RIM = ("head", "nose", "turban", "wind0", "wind1", "tail", "neckcloth")


def materials() -> None:
    M.update(
        stone=mat("stone", (128, 98, 84), 0.9, mottle=0.3, scale=14),
        char=mat("char", (44, 26, 20), 0.9, emit=(255, 90, 20), strength=0.5),
        frontlog=mat("frontlog", (46, 28, 18), 1.0, emit=(255, 82, 16), strength=0.06, mottle=0.5, scale=25),
        cut=mat("cut", (170, 122, 78), 0.9, mottle=0.25, scale=30),
        ember=mat("ember", (80, 30, 10), 0.9, emit=(255, 110, 20), strength=5.0, mottle=0.6, scale=18),
        sandstone=mat("sandstone", (168, 90, 56), 0.95, mottle=0.14, scale=2.0),
        sandstone2=mat("sandstone2", (132, 62, 46), 0.95, mottle=0.14, scale=2.5),
        sandstone3=mat("sandstone3", (190, 118, 68), 0.95, mottle=0.12, scale=3.0),
        sandrock=mat("sandrock", (150, 92, 64), 0.95, mottle=0.2, scale=8),
        brush=mat("brush", (96, 84, 52), 0.95),
        robe=mat("robe", (38, 62, 176), 0.85, mottle=0.06, scale=12, emit=(24, 40, 128), strength=0.22),
        robeshade=mat("robeshade", (24, 36, 112), 0.9, emit=(16, 24, 80), strength=0.18),
        sash=mat("sash", (188, 34, 46), 0.85, emit=(128, 16, 28), strength=0.22),
        amber=mat("amber", (236, 160, 44), 0.85, emit=(170, 96, 20), strength=0.2),
        wrap=mat("wrap", (174, 167, 151), 0.9, emit=(150, 138, 118), strength=0.2),
        wrapshade=mat("wrapshade", (141, 128, 108), 0.9, emit=(110, 96, 76), strength=0.16),
        skin=mat("skin", (198, 128, 86), 0.9, emit=(150, 82, 46), strength=0.22),
        dark=mat("dark", (18, 11, 12), 0.7),
        lip=mat("lip", (128, 60, 42), 0.9),
        sandal=mat("sandal", (92, 48, 28), 0.8, emit=(52, 24, 12), strength=0.12),
        camel=mat("camel", (206, 150, 88), 0.95, mottle=0.1, scale=22, emit=(116, 72, 36), strength=0.14),
        camelleg=mat("camelleg", (180, 122, 72), 0.95, mottle=0.1, scale=22, emit=(96, 56, 28), strength=0.12),
        camelpale=mat("camelpale", (232, 196, 140), 0.95, emit=(130, 100, 66), strength=0.12),
        camelfur=mat("camelfur", (128, 76, 44), 0.95, mottle=0.2, scale=30, emit=(70, 36, 18), strength=0.12),
        blanket=mat("blanket", (178, 38, 52), 0.9, mottle=0.08, scale=20, emit=(120, 18, 30), strength=0.18),
        trim=mat("trim", (40, 150, 150), 0.9, emit=(18, 92, 96), strength=0.18),
        rope=mat("rope", (70, 40, 26), 0.9),
        brass=mat("brass", (190, 132, 48), 0.35, emit=(96, 60, 18), strength=0.14),
        glass=mat("glass", (240, 190, 96), 0.3, emit=(220, 140, 40), strength=0.5),
        glassflat=flat("glassflat", desertpose.GLASS), rimflat=flat("rimflat", desertpose.RIM),
        leather=mat("leather", (130, 72, 38), 0.8, mottle=0.2, scale=16, emit=(80, 40, 18), strength=0.12),
    )


def merge(name: str, parts: list, m, group: str, voxel: float = 0.028, smooth: int = 4):
    """One continuous surface out of overlapping closed parts, so that no joint looks stuck on."""
    bm = bmesh.new()
    for o in parts:
        bm.from_mesh(o.data)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for o in parts:
        data = o.data
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(data)
    me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    coll(group).objects.link(ob)
    mod = ob.modifiers.new("remesh", "REMESH")
    mod.mode, mod.voxel_size, mod.use_smooth_shade = "VOXEL", voxel, True
    if smooth:
        s = ob.modifiers.new("smooth", "SMOOTH")
        s.factor, s.iterations = 0.6, smooth
    return ob


# ------------------------------------------------------------------------------------------------ sand, wall
def sand_material(shades: list):
    """Warm sand with soft contact shade painted in where the characters lie: (col, row, half width px, depth m, darkest)."""
    m = mat("sand", (198, 138, 88), 0.95, mottle=0.08, scale=1.6)
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    colour = bsdf.inputs["Base Color"].links[0].from_socket
    geo = nt.nodes.new("ShaderNodeNewGeometry")

    def node(kind, **props):
        n = nt.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    for col, row, half, deep, darkest in shades:
        d = 630.0 / (row - st.HORIZON)
        at = world(col, row, d)
        away, squash, dist = (node("ShaderNodeVectorMath", operation="SUBTRACT"), node("ShaderNodeVectorMath", operation="MULTIPLY"),
                              node("ShaderNodeVectorMath", operation="LENGTH"))
        nt.links.new(geo.outputs["Position"], away.inputs[0])
        away.inputs[1].default_value = (at.x, at.y, at.z)
        nt.links.new(away.outputs[0], squash.inputs[0])
        squash.inputs[1].default_value = (1 / px(half, d), 1 / deep, 0.0)
        nt.links.new(squash.outputs[0], dist.inputs[0])
        shade = node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        for k, v in (("From Min", 0.55), ("From Max", 1.25), ("To Min", darkest), ("To Max", 1.0)):
            shade.inputs[k].default_value = v
        nt.links.new(dist.outputs["Value"], shade.inputs["Value"])
        scaled = node("ShaderNodeVectorMath", operation="SCALE")
        nt.links.new(colour, scaled.inputs[0])
        nt.links.new(shade.outputs["Result"], scaled.inputs["Scale"])
        colour = scaled.outputs[0]
    nt.links.new(colour, bsdf.inputs["Base Color"])
    return m


def build_sand(comp: dict) -> None:
    t, c = comp["traveller"], comp["camel"]
    f = c["facing"]
    shades = [(c["col"] - f * 2, ground_row(c["d"]) + 1, 68 * c["size"], 0.55, 0.34),
              (c["col"] + f * 56, ground_row(c["d"]), 20, 0.35, 0.55),
              (t["col"] + t["facing"] * 6, ground_row(t["d"]) + 2, 36 * t["size"], 0.42, 0.42)]
    fc, fd = comp["fire"]
    fire = world(fc, ground_row(fd), fd)
    xs = np.concatenate([np.linspace(-60, -9, 30), np.linspace(-8, 8, 170), np.linspace(9, 60, 30)])
    ys = np.concatenate([np.linspace(4, 14, 130), np.linspace(14.3, 40, 90), np.linspace(42, 400, 60)])
    verts = []
    for y in ys:
        for x in xs:
            far = min(1.0, max(0.0, (math.hypot(x - fire.x, y - fd) - 2.0) / 5.0))
            wob = 1.7 * bnoise.noise(Vector((x * 0.35, y * 0.3, 1.0)))
            ripple = 0.016 * math.sin((y + x * 0.35 + wob) * 7.5) * (0.35 + 0.65 * far)
            dune = far * 0.22 * bnoise.noise(Vector((x * 0.22, y * 0.16, 3.0))) * min(1.0, max(0.0, (y - 11.0) / 6.0))
            verts.append((x, y, ripple + dune))
    nx = len(xs)
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(len(ys) - 1) for i in range(nx - 1)]
    mesh("ground", verts, faces, sand_material(shades), "static")
    rng = random.Random(4)
    for i in range(46):                                                   # a scatter of small stones, none under the fire
        d, col, r = rng.uniform(6.6, 14.0), rng.uniform(2, 318), rng.uniform(0.6, 1.8)
        if abs(col - fc) < 50 and abs(d - fd) < 1.4:
            continue
        blob(f"floorpeb{i}", world(col, ground_row(d), d), px(r * 1.5, d), px(r, d), px(r * 0.6, d), M["sandrock"], "static", sub=1, jitter=0.4, seed=i)


def wall_d(c: float, r: float) -> float:
    """The sandstone face: rounded flutes running down it, cut across by beds of stone."""
    warp = r + 7.0 * bnoise.noise(Vector((c * 0.02, r * 0.01, 2.0)))
    flute = abs(bnoise.noise(Vector((c * 0.045, r * 0.006, 0.4))))
    bed = bnoise.noise(Vector((c * 0.006, warp * 0.13, 0.7)))
    return 12.6 - 1.5 * flute - 0.45 * bed


def build_wall(comp: dict) -> None:
    poly = comp["wall"]
    step = 2.5
    cols, rows = np.arange(-40, 140, step), np.arange(-24, 196, step)
    rng = random.Random(5)
    verts, faces, index = [], [], []
    for r in rows:
        for c in cols:
            jc, jr = c + rng.uniform(-0.5, 0.5), r + rng.uniform(-0.5, 0.5)
            verts.append(world(jc, jr, wall_d(jc, jr)))
    n = len(cols)
    for j in range(len(rows) - 1):
        for i in range(n - 1):
            a = j * n + i
            c, r = cols[i] + 1.2, rows[j] + 1.2
            if rm.inside(poly, c, r):
                warp = r + 7.0 * bnoise.noise(Vector((c * 0.02, r * 0.01, 2.0))) + c * 0.06
                band = bnoise.noise(Vector((3.3, warp * 0.11, 0.2)))
                k = 1 if band < -0.12 else 2 if band > 0.22 else 0
                faces += [(a, a + 1, a + n), (a + 1, a + n + 1, a + n)]
                index += [k, k]
    mesh("wall", verts, faces, M["sandstone"], "static", smooth=False, mats=[M["sandstone"], M["sandstone2"], M["sandstone3"]], index=index)
    for k, ((x0, y0), (x1, y1)) in enumerate(zip(poly[1:-1], poly[2:-1])):     # boulders along the edge, so the outline is broken stone
        length = math.hypot(x1 - x0, y1 - y0)
        count = max(1, int(length / 9))
        for s in range(count):
            u = (s + rng.random() * 0.5) / count
            c, r = x0 + (x1 - x0) * u - rng.uniform(2, 5), y0 + (y1 - y0) * u
            if r > 186:
                continue
            d = wall_d(c, r) - 0.1
            size = rng.uniform(5.0, 9.0)
            blob(f"wallrim{k}_{s}", world(c, r, d), px(size, d), px(size, d), px(size * 0.75, d),
                 M["sandstone" if (k + s) % 3 else "sandstone2"], "static", sub=3, jitter=0.4, seed=200 + k * 10 + s)
    for k, (dc, rr) in enumerate(((6, 7), (16, 5))):                        # fallen blocks at the foot
        base = comp["wall"][-2][0]
        d = 11.0
        c = base + dc - 10
        blob(f"wallfoot{k}", world(c, ground_row(d), d), px(rr * 1.4, d), px(rr, d), px(rr, d), M["sandrock"], "static", sub=2, jitter=0.45, seed=300 + k)


# ------------------------------------------------------------------------------------------------ traveller
def head(P, R, s: int, g: str, x: float, y: float, tip: float, watching: bool = False, collar: tuple | None = None) -> None:
    """A calm face, eyes closed (the lids curved upwards when watching the sky), under a wound headcloth with its end down the back.
    tip: degrees the head lies back. collar: (x, y, tip) of the neckcloth when it stays down while the head goes back."""
    HEAD = 8.6
    centre = P(x, y, -0.12)
    fwd = Vector((s * math.cos(YAW), -math.sin(YAW), 0.0))
    side = Vector((-s * math.sin(YAW), -math.cos(YAW), 0.0))
    K = lambda f, n, u: centre + fwd * R(f) + side * R(n) + Vector((0, 0, R(u)))

    def S(phi, el, lift=0.0):
        a, e, r = math.radians(phi), math.radians(el), HEAD + lift
        return K(r * math.cos(e) * math.cos(a), r * math.cos(e) * math.sin(a), r * math.sin(e))

    before = set(coll(g).objects)
    blob("head", centre, R(HEAD), R(HEAD), R(HEAD), M["skin"], g, sub=4)
    blob("nose", S(2, -8, 0.3), R(1.6), R(1.6), R(1.8), M["skin"], g, sub=2)
    for k, phi in enumerate((-24, 27)):
        if watching:
            tube(f"eye{k}", [S(phi - 12, -1.0, 0.5), S(phi - 4, 3.5, 0.6), S(phi + 4, 3.5, 0.6), S(phi + 12, -1.0, 0.5)],
                 [R(0.45), R(0.65), R(0.65), R(0.45)], M["dark"], g, sides=8)          # lids curved upwards: content, not staring
        else:
            tube(f"eye{k}", [S(phi - 12, 3, 0.5), S(phi - 4, -1.5, 0.6), S(phi + 4, -1.5, 0.6), S(phi + 12, 3, 0.5)],
                 [R(0.5), R(0.75), R(0.75), R(0.5)], M["dark"], g, sides=8)
        tube(f"brow{k}", [S(phi - 12, 13, 0.4), S(phi + 1, 16, 0.5), S(phi + 12, 12, 0.4)], [R(0.45), R(0.6), R(0.45)], M["lip"], g, sides=6)
    wide, up = (4, 2) if watching else (0, 0)             # the smile under the stars is a little wider
    tube("mouth", [S(-10 - wide, -27 + up, 0.3), S(1, -31, 0.45), S(12 + wide, -27 + up, 0.3)], [R(0.3), R(0.45), R(0.3)], M["lip"], g, sides=8)
    # the headcloth: a low dome and two windings, pushed a little back from the brow
    tube("turban", [K(-0.6, 0, 3.6), K(-1.4, 0, 8.0), K(-2.6, 0, 11.6)], [R(9.6), R(8.8), R(4.0)], M["wrap"], g, sides=28)
    for k, (up, tilt, rad) in enumerate(((5.0, 1.6, 9.3), (7.8, -1.4, 8.4))):
        ring = [K(rad * math.cos(a) - 0.9, rad * math.sin(a), up + tilt * math.sin(a) + (1.6 if k == 0 else 0.6) * math.cos(a))
                for a in np.linspace(0, 2 * math.pi, 25)]
        tube(f"wind{k}", ring, [R(1.7)] * len(ring), M["wrap" if k else "wrapshade"], g, sides=10)
    tube("tail", [K(-7.5, -2, 6), K(-9.8, -1, -1), K(-10.5, 1, -9), K(-9.0, 2, -17)], [R(4.6), R(4.6), R(4.0), R(2.4)], M["wrap"], g,
         sides=18, fold=0.18, folds=5, depth=0.8)
    def lean(objects, ax: float, ay: float, degrees: float) -> None:
        neck = P(ax, ay - 7, -0.12)
        move = Matrix.Translation(neck) @ Matrix.Rotation(math.radians(degrees), 4, fwd.cross(Vector((0, 0, 1)))) @ Matrix.Translation(-neck)
        for o in objects:
            o.data.transform(move)

    if tip:
        lean(set(coll(g).objects) - before, x, y, tip)
    cx, cy, ctip = collar or (x, y, tip)
    centre = P(cx, cy, -0.12)                           # K is about this point from here on
    cloth = tube("neckcloth", [K(1.5, -6.5, -6.5), K(5.0, 0, -8.6), K(1.5, 6.5, -6.5)], [R(2.4), R(3.2), R(2.4)], M["robeshade"], g, sides=12)
    if ctip:
        lean([cloth], cx, cy, ctip)


def hand(P, R, g: str, x: float, y: float, dy: float, name: str) -> None:
    """Small: a palm, a thumb and the line between two fingers."""
    blob(f"{name}palm", P(x, y, dy), R(2.7), R(2.2), R(2.3), M["skin"], g, sub=3)
    tube(f"{name}fingers", [P(x + 0.5, y - 0.3, dy - 0.05), P(x + 4.0, y - 0.8, dy - 0.05)], [R(1.8), R(1.2)], M["skin"], g, sides=10)
    tube(f"{name}thumb", [P(x - 0.5, y + 1.2, dy - 0.05), P(x + 2.0, y + 3.0, dy - 0.05)], [R(1.2), R(0.8)], M["skin"], g, sides=8)


def flat(name: str, linear: tuple):
    """A colour no light changes, given as the renderer's own linear values."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = linear + (1.0,)
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def teaglass(P, R, g: str, x: float, y: float, dy: float, tilt: float = 0.0) -> None:
    """tilt: radians the top leans back towards the drinker. One colour and size in every pose."""
    ux, uy = -math.sin(tilt), math.cos(tilt)
    at = lambda u, e=0.0: P(x + ux * u, y + uy * u, dy + e)
    tube("glass", [at(0.0), at(5.6)], [R(2.0), R(2.5)], M["glassflat"], g, sides=14, smooth=False)
    tube("glassrim", [at(5.3, -0.005), at(6.0, -0.005)], [R(2.6)] * 2, M["rimflat"], g, sides=14, smooth=False)


def build_traveller(comp: dict, pose: dict | None = None) -> None:
    t = comp["traveller"]
    c, d, s, size = t["col"], t["d"], t["facing"], t["size"]
    g = "who"
    q = pose or desertpose.WHO
    lift = 0.8 * q["breath"]                # the chest, the shoulder and the head
    base = ground_row(d)
    P = lambda x, y, dy=0.0: world(c + s * x * size, base - y * size, d + dy)        # x: art px forwards, y: up from the sand
    R = lambda n: px(n * size, d)

    def part(pts, radii, dy=0.0, sides=18):
        return tube("p", [P(x, y, dy + e) for x, y, e in pts], [R(r) for r in radii], M["robe"], g, sides=sides)

    if t["pose"] == "recline":
        # leant back on the camel's side, one knee up, a glass of tea resting on it
        merge("robe", [
            part([(2, 10, 0), (-7, 20, 0.04), (-15, 33 + lift, 0.06), (-20, 43 + lift, 0.04)], [11, 10.5, 11.5, 5.5]),
            part([(0, 9, -0.1), (12, 19, -0.16), (21, 28, -0.2)], [10.5, 8, 5.8]),
            part([(21, 28, -0.2), (27, 18, -0.2), (32, 8, -0.2)], [5.8, 5.2, 4.6]),
            part([(0, 8, 0.12), (18, 9, 0.12), (34, 6, 0.1)], [9, 6.6, 4.6]),
            part([(-4, 6, -0.05), (10, 6, -0.1), (22, 4, -0.08)], [8, 6, 3.5]),           # the skirt of the robe spread on the sand
        ], M["robe"], g)
        for k, (x, y, dy) in enumerate(((33, 6, -0.22), (36, 5, 0.1))):
            tube(f"sandal{k}", [P(x - 1, y + 2, dy), P(x + 2, y - 2.5, dy), P(x + 8, y - 3, dy - 0.03)], [R(3.6), R(3.6), R(2.6)], M["sandal"], g, sides=14)
        tube("sash", [P(-8, 12, -0.45), P(-2, 17, -0.56), P(5, 19, -0.45)], [R(2.4), R(3.0), R(2.4)], M["sash"], g, sides=12)
        tube("sashend", [P(-6, 13, -0.56), P(-8, 6, -0.62), P(-9, 1, -0.62)], [R(2.4), R(2.2), R(1.0)], M["sash"], g, sides=10, depth=0.5)
        u = q["sip"]                            # 0: the glass rests on the knee; 1: at the mouth
        v = math.sin(math.pi * u)               # the way up swings forward of a straight line
        go = lambda a, b, bow=(0.0, 0.0): (a[0] + (b[0] - a[0]) * u + bow[0] * v, a[1] + (b[1] - a[1]) * u + bow[1] * v)
        sh = (-18, 38 + lift)
        elbow = go((-14, 27), (-10, 28.5))
        fore = go((-8, 19), (-2, 27), (1.0, 0.0))
        wrist = go((3, 22), (-2.6, 36), (5.0, 0.0))
        cuff = go((13, 27), (-4.8, 41.7), (6.0, 0.0))
        palm = go((16.6, 28.6), (-7.6, 44.1), (6.5, 0.0))
        cup = go((19.6, 27.6), (-11.4, 44.5), (6.0, 0.0))
        arm = tube("arm", [P(*sh, -0.3), P(*elbow, -0.5), P(*fore, -0.56), P(*wrist, -0.52), P(*cuff, -0.42)],
                   [R(5.6), R(5.4), R(5.0), R(4.4), R(3.4)], M["robeshade"], g, sides=20)
        merge("sleeve", [arm], M["robe"], g, voxel=0.018, smooth=6)
        along = Vector((cuff[0] - wrist[0], cuff[1] - wrist[1])).normalized()
        tube("cuff", [P(cuff[0] - along.x, cuff[1] - along.y, -0.43), P(cuff[0] + 1.4 * along.x, cuff[1] + 1.4 * along.y, -0.42)], [R(3.6)] * 2,
             M["sash"], g, sides=14, smooth=False)
        hand(P, R, g, palm[0], palm[1], -0.44, "near")
        drink = desertpose.drink(q)
        teaglass(P, R, g, cup[0], cup[1], -0.52 - 0.3 * u, math.radians(desertpose.SIP_TILT) * drink)     # nearer as it rises: the whole glass stays clear of the collar
        at = (-21.5 - 1.0 * q["gaze"], 51 + lift + 1.0 * q["gaze"])
        head(P, R, s, g, *at, 6.0 + 8.0 * drink + desertpose.GAZE_TIP * q["gaze"], q["gaze"] > 0.4, collar=(-21.5, 51 + lift, 6.0))
    else:
        # cross-legged and upright on a rug, both hands round a glass of tea
        merge("robe", [
            part([(0, 9, 0.05), (0, 22, 0.04), (1, 34, 0.02), (2, 41, 0.0)], [13, 10.5, 11, 5.5]),
            part([(-2, 9, -0.1), (10, 9, -0.3), (21, 9, -0.25)], [9, 8, 6]),
            part([(21, 9, -0.25), (8, 5, -0.55), (-6, 4, -0.55)], [6, 4.8, 3.8]),
            part([(2, 9, -0.1), (-10, 9, -0.2), (-20, 9, -0.1)], [9, 8, 6]),
            part([(-20, 9, -0.1), (-8, 5, -0.45), (6, 4, -0.5)], [6, 4.8, 3.6]),
            part([(-16, 4, 0.1), (0, 5, 0.0), (16, 4, 0.0)], [5, 8, 5]),
        ], M["robe"], g)
        tube("foot", [P(-6, 4, -0.68), P(-12, 3.5, -0.68), P(-16, 3, -0.62)], [R(2.8), R(2.6), R(1.8)], M["sandal"], g, sides=12)
        tube("sash", [P(-11, 18, -0.28), P(-1, 16.5, -0.55), P(11, 17, -0.4)], [R(2.4), R(3.0), R(2.4)], M["sash"], g, sides=12)
        for name, pts, dy in (("near", [(-6, 36), (-10, 25), (-5, 20), (4, 21), (10, 23)], -0.55),
                              ("far", [(8, 36), (13, 28), (17, 24), (18, 23), (16, 23.5)], 0.0)):
            a = tube(name + "arm", [P(x, y, dy) for x, y in pts], [R(4.4), R(4.2), R(3.8), R(3.3), R(2.7)], M["robe"], g, sides=20)
            merge(name + "sleeve", [a], M["robeshade"], g, voxel=0.02, smooth=2)
        tube("cuff", [P(9, 22.6, -0.55), P(11.4, 23.6, -0.55)], [R(3.5)] * 2, M["sash"], g, sides=14, smooth=False)
        hand(P, R, g, 13.2, 23.4, -0.58, "near")
        teaglass(P, R, g, 17.0, 21.6, -0.62)
        head(P, R, s, g, 3, 52, 0.0)
    for o in coll(g).objects:
        if o.name.startswith(("robe", "sandal", "foot")):
            o.visible_shadow = False                    # the shade under the traveller is painted into the sand


def build_rug(comp: dict) -> None:
    t = comp["traveller"]
    d, c = t["d"], t["col"]
    if t["pose"] != "cross":
        return
    edge = lambda x, dy, z: world(c + x, ground_row(d), d) + Vector((0, dy, z))
    for k, (near, far, m, z) in enumerate(((-0.92, 0.55, "blanket", 0.022), (-0.86, -0.76, "trim", 0.027), (-0.66, -0.60, "amber", 0.027),
                                           (0.30, 0.40, "trim", 0.027))):
        verts = [edge(-44, near, z), edge(46, near, z), edge(43, far, z), edge(-41, far, z)]
        mesh(f"floorrug{k}", verts, [(0, 1, 2, 3)], M[m], "static", smooth=False)


# ------------------------------------------------------------------------------------------------ camel
def build_camel(comp: dict, pose: dict | None = None) -> None:
    """Lying with its legs folded under it, the neck up and the head turned to the camp."""
    cam = comp["camel"]
    col, d, f, h, size = cam["col"], cam["d"], cam["facing"], cam["head"], cam["size"]
    g = "camel"
    q = pose or desertpose.CAMEL
    lift = 0.8 * q["breath"]                # the neck and the head; the body the traveller leans on stays still
    base = ground_row(d)
    P = lambda x, y, dy=0.0: world(col + f * x * size, base - y * size, d + dy)       # x: art px towards its chest
    R = lambda n: px(n * size, d)

    def part(pts, radii, m="camel", sides=20, depth=1.0):
        return tube("c", [P(*p) for p in pts], [R(r) for r in radii], M[m], g, sides=sides, depth=depth)

    merge("camelbody", [
        part([(-50, 24), (-34, 29), (-8, 28), (18, 28), (38, 27), (50, 24)], [12, 24, 25, 26, 21, 10], depth=0.8),
        part([(-10, 36), (-8, 47), (-6, 54), (-5, 58)], [27, 19, 10, 4], depth=0.75),                       # the hump
        part([(34, 24), (54, 20), (66, 31), (71, 50), (70, 68 + 0.4 * lift), (68, 84 + lift), (66, 92 + lift)], [18, 14, 10.5, 8.6, 7.8, 8.2, 8.6], depth=0.85),
    ], M["camel"], g)
    # the head, in profile: h = -1 looks back over its own body, +1 ahead
    hx = 66
    H = lambda x, y, dy=0.0: (hx + h * x, y + lift, dy)
    before = set(coll(g).objects)
    j = q["jaw"]
    merge("camelhead", [
        part([H(-4, 93), H(5, 95), H(13, 92), H(21, 87)], [9.6, 9.4, 7.2, 5.8], depth=0.75),
        part([H(14, 90), H(24, 87), H(29, 85)], [6.6, 6.0, 4.4], depth=0.75),
        part([H(4, 88), H(15 - 0.6 * j, 82 - 1.8 * j), H(24 - 1.2 * j, 80 - 2.6 * j)], [5.6, 4.0, 2.8], depth=0.7),                                  # the lower jaw and lip
    ], M["camel"], g, voxel=0.018, smooth=2)
    muzzle = tube("muzzle", [P(*H(23, 86, -0.02)), P(*H(29.6, 84.6, -0.02))], [R(5.3), R(3.6)], M["camelpale"], g, sides=16, depth=0.9)
    muzzle.name = "camelmuzzle"
    tube("camelmouth", [P(*H(31, 82.6 - 0.6 * j, -0.12)), P(*H(24, 81.6 - 1.8 * j, -0.16)), P(*H(16, 83.6 - 1.0 * j, -0.17))], [R(0.5), R(0.8), R(0.45)], M["rope"], g, sides=8)
    tube("camelnostril", [P(*H(28.4, 87.6, -0.11)), P(*H(31, 86.2, -0.11))], [R(1.0), R(0.7)], M["dark"], g, sides=8)
    if q["blink"]:                              # the lid comes down to a single line
        tube("cameleye", [P(*H(3.6, 95.6, -0.20)), P(*H(7.4, 94.4, -0.21)), P(*H(11.2, 95.2, -0.20))], [R(0.45), R(0.55), R(0.45)], M["lip"], g, sides=8)
        tube("cameleyelid", [P(*H(3.0, 97.0, -0.19)), P(*H(7.6, 96.8, -0.21)), P(*H(12, 96.4, -0.19))], [R(1.0), R(1.8), R(0.9)], M["camel"], g, sides=8)
    else:
        tube("cameleye", [P(*H(3.6, 96.6, -0.19)), P(*H(7.4, 95.0, -0.20)), P(*H(11.2, 96.0, -0.19))], [R(0.8), R(1.2), R(0.8)], M["dark"], g, sides=8)
        tube("cameleyelid", [P(*H(3.0, 98.8, -0.18)), P(*H(7.6, 99.4, -0.19)), P(*H(12, 97.6, -0.18))], [R(0.8), R(1.4), R(0.7)], M["camelfur"], g, sides=8)
    e = q["ear"]
    for k, (dx, dy) in enumerate(((0.0, -0.17), (5.0, 0.12))):
        f1 = e if k == 0 else 0.0               # the near ear flicks back
        tube(f"camelear{k}", [P(*H(-2 + dx, 99, dy)), P(*H(-6 + dx - 2.4 * f1, 105 - 1.6 * f1, dy)), P(*H(-8 + dx - 4.6 * f1, 108.6 - 5.0 * f1, dy))], [R(3.6), R(2.6), R(0.5)],
             M["camel"], g, sides=10, depth=0.6)
    tube("camelinner", [P(*H(-3, 100, -0.23)), P(*H(-6.2 - 2.4 * e, 105.6 - 2.0 * e, -0.22))], [R(1.6), R(0.5)], M["camelfur"], g, sides=8, depth=0.5)
    for k, (x, y) in enumerate(((-2, 102.6), (2, 103), (5.4, 101.6))):                                      # the tuft on the crown
        blob(f"cameltuft{k}", P(*H(x, y - 1.6, -0.02)), R(3.2), R(3.0), R(2.6), M["camelfur"], g, sub=3, jitter=0.5, seed=20 + k)
    for k in range(7):                                                                                      # shaggy throat
        u = k / 6.0
        x, y = 64 + 12 * math.sin(u * 2.6), 27 + 46 * u
        x = float(np.interp(y, (27, 40, 55, 75), (58, 76, 77, 74)))
        blob(f"camelshag{k}", P(x, y, -0.02), R(3.0), R(3.2), R(5.0), M["camelfur"], g, sub=3, jitter=0.6, seed=40 + k)
    # halter: a band round the nose, a strap up past the eye, a rope down to the sand
    tube("camelnoseband", [P(*H(19, 92.6, -0.14)), P(*H(20.4, 87, -0.21)), P(*H(18.6, 81.6, -0.13))], [R(1.3)] * 3, M["trim"], g, sides=8)
    tube("camelcheek", [P(*H(20, 89, -0.21)), P(*H(8, 90, -0.22)), P(*H(-4, 96, -0.19))], [R(1.0)] * 3, M["trim"], g, sides=8)
    tube("camelrope", [P(*H(19.6, 84, -0.2)), P(66 + h * 24, 62, -0.35), P(78, 36, -0.5), P(84, 12, -0.6), P(76, 1.6, -0.75)], [R(0.8)] * 5,
         M["rope"], g, sides=6)
    tube("camelbell", [P(*H(19, 82, -0.2)), P(*H(19, 77.6, -0.2))], [R(1.4), R(2.4)], M["brass"], g, sides=10, smooth=False)
    if q["turn"]:                               # the whole head swings a little towards the camp, about the top of the neck
        neck = P(hx, 90 + lift, 0.0)
        move = Matrix.Translation(neck) @ Matrix.Rotation(math.radians(24.0 * q["turn"]) * (1 if f * h < 0 else -1), 4, "Z") @ Matrix.Translation(-neck)
        for o in set(coll(g).objects) - before:
            if o.name.startswith("camelrope"):  # only the end at the nose goes with it
                for vert in o.data.vertices:
                    w = max(0.0, min(1.0, (vert.co.z - P(78, 36, 0.0).z) / (P(hx, 84, 0.0).z - P(78, 36, 0.0).z)))
                    vert.co += (move @ vert.co - vert.co) * w
            else:
                o.data.transform(move)

    # folded legs: the foreleg's knee out ahead on the sand, the hind leg doubled along the flank
    for k, (dy, lift) in enumerate(((0.30, 1.5), (-0.34, 0.0))):
        merge(f"camelfore{k}", [part([(34, 20, dy), (48, 9 + lift, dy), (60, 7 + lift, dy)], [10.5, 7.6, 6.6], "camelleg"),
                                part([(60, 7 + lift, dy), (50, 4.6 + lift, dy - 0.16), (36, 4.4 + lift, dy - 0.16)], [6.6, 4.6, 4.0], "camelleg")],
              M["camelleg"], g, voxel=0.022, smooth=2)
        tube(f"camelpad{k}", [P(37, 4.2 + lift, dy - 0.18), P(29, 4.0 + lift, dy - 0.2)], [R(4.6), R(3.8)], M["camelfur"], g, sides=14)
    merge("camelhind", [part([(-38, 30, -0.3), (-28, 19, -0.42), (-18, 12, -0.45)], [15, 11, 7], "camelleg"),
                        part([(-18, 12, -0.45), (-32, 6, -0.52), (-48, 5, -0.5)], [7, 5.4, 4.4], "camelleg"),
                        part([(-18, 11, -0.45), (-6, 5, -0.55), (6, 4.6, -0.55)], [6, 4.6, 3.8], "camelleg")], M["camelleg"], g, voxel=0.022, smooth=2)
    tube("camelhoof", [P(4, 4.6, -0.57), P(12, 4.0, -0.58)], [R(4.4), R(3.8)], M["camelfur"], g, sides=14)
    tube("cameltail", [P(-56, 31, -0.1), P(-63, 22, -0.3), P(-64, 11, -0.4)], [R(3.6), R(2.4), R(2.0)], M["camel"], g, sides=10)
    blob("camelbrush", P(-64, 9, -0.42), R(4.0), R(3.4), R(6.4), M["camelfur"], g, sub=3, jitter=0.55, seed=61)

    # a woven blanket over the hump with a teal hem and tassels, and a leather bag hung from it
    front = -0.56
    drape = [(-24, 58), (-8, 70), (8, 58)]
    for k, (dy, low) in enumerate(((front, 30), (front + 0.2, 34))):
        verts = [P(-32, low, dy), P(16, low, dy), P(12, 46, dy), P(5, 56, dy + 0.14), P(-7, 61, dy + 0.24), P(-19, 57, dy + 0.14), P(-28, 46, dy)]
        if k == 0:
            mesh("camelblanket", verts, [tuple(range(len(verts)))], M["blanket"], g, smooth=False)
    for k, (y, m) in enumerate(((31.5, "trim"), (37.0, "amber"), (42.0, "trim"))):
        tube(f"camelstripe{k}", [P(-31 + k * 1.5, y, front - 0.03), P(-8, y - 1.0, front - 0.05), P(15 - k * 1.8, y, front - 0.03)],
             [R(1.8 if k == 0 else 1.2)] * 3, M[m], g, sides=8)
    for k in range(7):
        x = -30 + k * 7.4
        tube(f"cameltassel{k}", [P(x, 29.5, front - 0.02), P(x, 24.5, front - 0.02)], [R(0.6), R(2.0)], M["amber" if k % 2 else "trim"], g, sides=8)
    for o in coll(g).objects:
        o.visible_shadow = False                        # its shade is painted into the sand (sand_material)


# ------------------------------------------------------------------------------------------------ lights
def lights(comp: dict) -> None:
    def light(name, kind, loc, colour, energy, radius=None, rot=None, only=None, shadow=True):
        la = bpy.data.lights.new(name, kind)
        la.color, la.energy = colour, energy
        if radius is not None:
            la.shadow_soft_size = radius
        la.use_shadow = shadow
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
    camel_meshes = set(coll("camel").objects)
    rest = [o for o in bpy.context.scene.collection.all_objects if o.type == "MESH" and o not in camel_meshes]
    light("fire_camel", "POINT", fire + Vector((0, -0.6, 0.75)), (1.0, 0.50, 0.18), 105.0, 0.45, only=list(camel_meshes))
    light("fire", "POINT", fire + Vector((0, -0.05, 0.62)), (1.0, 0.45, 0.12), 190.0, 0.30, only=rest)
    light("fire_high", "POINT", fire + Vector((0, -0.30, 1.30)), (1.0, 0.55, 0.20), 85.0, 0.45, only=rest)
    light("fire_front", "POINT", fire + Vector((0.3 * comp["traveller"]["facing"], -1.0, 0.8)), (1.0, 0.62, 0.30), 18.0, 0.35, only=rest)
    meshes = [o for o in bpy.context.scene.collection.all_objects if o.type == "MESH"]
    floor = [o for o in meshes if o.name == "ground" or o.name.startswith("floor")]
    wall = [o for o in meshes if o.name.startswith("wall")]
    living = list(coll("who").objects) + list(coll("camel").objects)
    other = [o for o in meshes if o not in floor]
    # the sand gets warmth only: any sky light on it turns it muddy
    light("floor", "SUN", (0, 0, 20), (1.0, 0.64, 0.42), 0.34, rot=(0, 0, 0), only=floor, shadow=False)
    light("sky", "SUN", (0, 0, 20), (0.46, 0.46, 1.0), 0.34, rot=(math.radians(46), math.radians(34), 0), only=other)
    rim = [o for o in other if o.name not in NO_RIM and not o.name.startswith("wall")]
    side = -1 if comp["traveller"]["facing"] < 0 else 1
    light("rim", "SUN", (0, 0, 20), (0.45, 0.55, 1.0), 0.9, rot=(math.radians(-55), math.radians(30 * side), 0), only=rim)
    edge = max(x for x, _ in comp["wall"])
    light("wall_glow", "POINT", world(edge + 8, 130, 9.6), (1.0, 0.50, 0.22), 330.0, 1.2, only=wall)
    light("wall_low", "POINT", world(edge - 40, 160, 10.4), (1.0, 0.42, 0.18), 120.0, 1.0, only=wall)
    t, c = comp["traveller"], comp["camel"]
    light("fill", "POINT", world(fc + (t["col"] - fc) * 0.45, ground_row(t["d"]) - 70, t["d"] - 1.5), (1.0, 0.68, 0.44), 52.0, 0.9, only=living)
    light("glow", "POINT", world(fc + (t["col"] - fc) * 0.35, ground_row(t["d"]) - 50, t["d"] - 0.6), (1.0, 0.52, 0.18), 18.0, 0.5, only=list(coll("who").objects))
    light("fill_camel", "POINT", world(c["col"] + c["facing"] * 30, ground_row(c["d"]) - 100, c["d"] - 1.6), (1.0, 0.66, 0.42), 30.0, 0.8,
          only=list(coll("camel").objects))
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = st.lin((88, 54, 70))
    bg.inputs["Strength"].default_value = 0.55


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--comp", required=True, choices=sorted(desertcomps.COMPS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--poses", action="store_true", help="also one picture for every pose in desertpose.py")
    ap.add_argument("--redo", metavar="KIND[:FRAME],...", help="only the pose pictures of these actions; the other layers stay as they are")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    redo = set()
    for item in filter(None, (a.redo or "").split(",")):
        kind, _, k = item.partition(":")
        group, length, _ = desertpose.ACTIONS[kind]
        for f in [int(k)] if k else range(0, length, desertpose.STEP):
            p = desertpose.pose(kind, f)
            if p != desertpose.REST[group]:
                redo.add(desertpose.name(group, p))
    comp = desertcomps.COMPS[a.comp]
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials()
    for g in ("static", "front", "who", "camel"):
        coll(g)
    build_sand(comp)
    build_wall(comp)
    rm.build_fire(comp)
    build_rug(comp)
    build_traveller(comp)
    build_camel(comp)
    lights(comp)
    st.camera(a.samples)
    tmp = os.path.join(a.out, "_pass.exr")

    def relight() -> None:                      # light linking names the objects, so it is made again after a rebuild
        for ob in [o for o in bpy.context.scene.collection.objects if o.type == "LIGHT"]:
            la = ob.data
            bpy.data.objects.remove(ob)
            bpy.data.lights.remove(la)
        for c in [c for c in bpy.data.collections if "_receivers" in c.name]:
            bpy.data.collections.remove(c)
        lights(comp)

    builders = {"who": build_traveller, "camel": build_camel}

    def save(name: str, **arrays) -> None:
        np.savez_compressed(os.path.join(a.out, name + ".tmp.npz"), **arrays)
        os.replace(os.path.join(a.out, name + ".tmp.npz"), os.path.join(a.out, name + ".npz"))
        print(f"DONE {name} {time.time() - t0:.1f}s", flush=True)

    if not redo:
        st.show("static", "who", "camel")
        save("env", rgba=st.render(tmp).astype(np.float16))
        st.show("front")
        save("front", rgba=st.render(tmp).astype(np.float16))
        st.show("static", "who", "camel")                    # characters too, so no haze is laid over them
        bpy.context.view_layer.material_override = st.depth_material()
        z = st.render(tmp)
        save("depth", z=np.where(z[..., 3] > 0.5, z[..., 0], np.inf).astype(np.float32))
        bpy.context.view_layer.material_override = None
        st.show("static")                                   # without the two who move: what is behind them, and its distance
        save("bare", rgba=st.render(tmp).astype(np.float16))
        bpy.context.view_layer.material_override = st.depth_material()
        z = st.render(tmp)
        save("depthbare", z=np.where(z[..., 3] > 0.5, z[..., 0], np.inf).astype(np.float32))
        bpy.context.view_layer.material_override = None
    if a.poses or redo:
        dirty = None
        for name, (group, pose) in sorted(desertpose.every_pose().items(), key=lambda kv: kv[1][0]):
            if redo and name not in redo:
                continue
            if dirty and dirty != group:        # the other one goes back to rest
                st.clear(dirty)
                builders[dirty](comp)
            st.clear(group)
            builders[group](comp, pose)
            dirty = group
            relight()
            st.show("static", "who", "camel")
            save(name, rgba=st.render(tmp).astype(np.float16))
    if os.path.exists(tmp):
        os.remove(tmp)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
