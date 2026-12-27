"""The beach-keeper scene for a vertical (9:16) frame: the still layers and poses for beachshort.py.

    Blender -b --factory-startup --python blender/beach_short.py -- --out DIR [--samples 32] [--only env,front,grass,depth,keeper,cat]

Everything is beach_keeper.py's. The camera is the same one, looking through a tall window of the wide picture's own grid (columns 88..268,
rows -60..260), so the keeper and the fire keep their pixels. To fit the narrow frame the cat moves to the foreground, the headland with the
lighthouse moves over the keeper, the boat moves in behind the fire and the dune grass is replanted in the two near corners.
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
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import beach_keeper as bk                                                       # noqa: E402
from beach_keeper import F, M, st, world, ground_row, px, coll, tube, clear     # noqa: E402

LEFT, TOP, COLS, ROWS = 88, -60, 180, 320       # the window, in the wide picture's art pixels
HEADLAND_DX, HEADLAND_D = 88.0, 142.0
BOAT_DX, BOAT_D = -28.0, 11.4
CAT_COL, CAT_D, CAT_SIZE = 150.0, 6.0, 1.12     # where the cat lies now, and how much larger than in the wide frame
KEEPER_POSES = ("idle", "reach1", "reach2")


def cat_move() -> Matrix:
    """Takes the cat (built at column 58, 8.2 m) to the foreground: its ground point lands on (CAT_COL, CAT_D), CAT_SIZE times larger."""
    a = world(58.0, ground_row(8.2) - 1.0, 8.2)
    b = world(CAT_COL, ground_row(CAT_D) - 1.0, CAT_D)
    return Matrix.Translation(b) @ Matrix.Scale(CAT_SIZE * CAT_D / 8.2, 4) @ Matrix.Translation(-a)


def moved(build, shift: Matrix) -> None:
    before = set(bpy.data.objects)
    build()
    for ob in set(bpy.data.objects) - before:
        ob.matrix_world = shift @ ob.matrix_world


def build_grass() -> None:
    rng = random.Random(31)
    for i, (col, d, h, n) in enumerate(((90, 4.6, 66, 42), (102, 3.9, 44, 26), (266, 5.0, 70, 40), (254, 4.1, 42, 22))):
        root = ground_row(d)
        for k in range(n):
            c = col + rng.gauss(0, 6)
            tall = h * rng.uniform(0.45, 1.0)
            lean = rng.gauss(0, 13)
            a = world(c, root + rng.uniform(-2, 4), d + rng.uniform(-0.1, 0.1))
            m = world(c + lean * 0.35, root - tall * 0.66, d)
            b = world(c + lean, root - tall * (1.0 - min(0.35, abs(lean) / 50)), d)
            tube(f"blade{i}_{k}", [a, m, b], [px(1.15, d), px(0.8, d), px(0.15, d)], M["grass" if k % 3 else "grassdry"], "grass", sides=4)


def camera(samples: int) -> None:
    st.camera(samples)
    cam = bpy.context.scene.camera.data
    cam.sensor_fit = "HORIZONTAL"
    cam.lens = 36.0 * F / COLS
    cam.shift_x = (LEFT + COLS / 2 - 160.0) / COLS
    cam.shift_y = (st.HORIZON - (TOP + ROWS / 2)) / COLS
    cam.clip_end = 1000.0
    r = bpy.context.scene.render
    r.resolution_x, r.resolution_y = COLS * 4, ROWS * 4


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--only", default="", help="comma list of env,front,grass,depth,keeper,cat (default all)")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    want = set(a.only.split(",")) if a.only else {"env", "front", "grass", "depth", "keeper", "cat"}
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bk.materials()
    for g in ("static", "front", "grass", "keeper", "cat"):
        coll(g)
    lit = {}

    def link(light: str, group: str) -> None:
        if light in lit:
            for o in coll(group).objects:
                lit[light].objects.link(o)

    def keeper(pose: str, breath: float) -> None:
        clear("keeper")
        bk.build_keeper(pose, breath)
        link("face_warm", "keeper")

    def cat(pose: str, breath: float) -> None:
        clear("cat")
        moved(lambda: bk.build_cat(pose, breath), cat_move())
        link("cat_warm", "cat")

    bk.build_sand()
    moved(bk.build_headland, Matrix.Translation((px(HEADLAND_DX, HEADLAND_D), 0, 0)))
    moved(bk.build_boat, Matrix.Translation((px(BOAT_DX, BOAT_D), 0, 0)))
    bk.build_fire()
    bk.build_seat()
    build_grass()
    bk.build_keeper("idle", 0.0)
    moved(lambda: bk.build_cat("rest", 0.0), cat_move())
    bk.lights()
    bk.fill_lights(list(coll("cat").objects), list(coll("keeper").objects), [])
    warm = bpy.data.objects["cat_warm"]
    warm.location = cat_move() @ warm.location
    warm.data.energy *= (CAT_SIZE * CAT_D / 8.2) ** 2            # nearer the cat by the same factor, so the same light on it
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
    for layer in ("front", "grass"):
        if layer in want:
            st.show(layer)
            save(layer, st.render(tmp))
    st.show("static", "keeper", "cat")
    if "cat" in want:
        for pose in bk.CAT_POSES:
            for j in range(bk.CAT_PHASES):
                cat(pose, math.sin(2 * math.pi * j / bk.CAT_PHASES))
                save(f"cat-{pose}-{j:02d}", st.render(tmp))
        cat("rest", 0.0)
    if "keeper" in want:
        for pose in KEEPER_POSES:
            for k in range(bk.BREATHS):
                keeper(pose, math.sin(2 * math.pi * k / bk.BREATHS))
                save(f"keeper-{pose}-{k}", st.render(tmp))
        keeper("idle", 0.0)
    if "depth" in want:                                     # last: it replaces every material
        bpy.context.view_layer.material_override = st.depth_material()
        def save_depth(name: str) -> None:
            z = st.render(tmp)
            np.savez_compressed(os.path.join(a.out, name + ".npz"), z=np.where(z[..., 3] > 0.5, z[..., 0], np.inf).astype(np.float32))
            print(f"DONE {name} {time.time() - t0:.1f}s", flush=True)

        save_depth("depth")
        for pose in KEEPER_POSES:                             # his own distances in every pose: see beachshort.Layers.pose
            for k in range(bk.BREATHS):
                keeper(pose, math.sin(2 * math.pi * k / bk.BREATHS))
                save_depth(f"depth-{pose}-{k}")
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
