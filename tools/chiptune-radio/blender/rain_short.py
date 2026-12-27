"""The rainy-forest scene for a vertical (9:16) frame: the still layers and poses for rainshort.py.

    Blender -b --factory-startup --python blender/rain_short.py -- --out DIR [--samples 32]

Everything is rain_musician.py's. The camera is the same one, looking through a tall window of the wide picture's own grid (rainpose.VERT),
so the musician keeps his pixels. To fit the narrow frame the fire is a little smaller and closer to the musician, the fox moves to the
foreground, the lute moves in and the rock opening is raised. The near floor, which fills the bottom of the tall frame, is dry warm
earth with a few small things on it (dry_floor).
"""
from __future__ import annotations

import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rain_musician as rm          # noqa: E402
import rainpose                     # noqa: E402

V = rainpose.VERT
rainpose.vertical()
rm.COMP = dict(rm.COMP, fire=V["fire"], flame=V["flame"], fox=V["fox"], opening=V["opening"],
               trees=rm.COMP["trees"] + V["trees"], rock_rows=V["rock_rows"], ground_from=V["ground_from"], dry_floor=True)
_camera = rm.st.camera


def camera(samples: int) -> None:
    _camera(samples)
    cam = bpy.context.scene.camera.data
    cam.sensor_fit = "HORIZONTAL"
    cam.lens = 36.0 * rm.F / V["cols"]
    cam.shift_x = (V["left"] + V["cols"] / 2 - 160.0) / V["cols"]
    cam.shift_y = (rm.st.HORIZON - (V["top"] + V["rows"] / 2)) / V["cols"]
    r = bpy.context.scene.render
    r.resolution_x, r.resolution_y = V["cols"] * 4, V["rows"] * 4


rm.st.camera = camera

if __name__ == "__main__":
    try:
        rm.main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
