"""Render a product page's hero scene in Blender from site/assets/stories/<product>/story.json.

    python3 scripts/stories/render_scene.py moderntex            # renders, encodes AVIF + WebP at 1600/1200/800
    python3 scripts/stories/render_scene.py moderntex --preview  # 32 samples, 800 px, no encode

The device is built from primitives (no Apple model or logo). The app capture is mapped onto the screen as an
emissive image under the Standard view transform, so its colours are not shifted. Film is transparent with a shadow
catcher, so one file sits on the dark and the light theme. Reproducible on the Blender version, device and seed
recorded in story.json; not bit-for-bit across machines.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
WIDTHS = (1600, 1200, 800)


def _host(argv: list[str]) -> None:
    """Outside Blender: check the busy rule, run Blender on this file, then encode."""
    product = argv[0]
    preview = "--preview" in argv
    story_dir = os.path.join(ROOT, "site", "assets", "stories", product)
    cfg = json.load(open(os.path.join(story_dir, "story.json")))
    busy = subprocess.run(["pgrep", "-f", "Blender.app/Contents/MacOS/Blender"], capture_output=True, text=True)
    if busy.stdout.strip():
        sys.exit("Blender is already running; one render at a time.")
    out_dir = os.environ.get("STORY_OUT") or os.path.join(tempfile.gettempdir(), "story-renders", product)
    os.makedirs(out_dir, exist_ok=True)
    for shot in cfg["shots"]:
        png = os.path.join(out_dir, f"{shot['name']}.png")
        cmd = [BLENDER, "-b", "--factory-startup", "-P", __file__, "--", story_dir, shot["name"], png,
               "preview" if preview else "final"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if "RENDERED" not in r.stdout:
            sys.exit(r.stdout[-3000:] + r.stderr[-3000:])
        print("rendered", png)
        if not preview:
            _encode(png, story_dir, shot["name"])


def _encode(png: str, story_dir: str, name: str) -> None:
    from PIL import Image

    im = Image.open(png)
    for w in WIDTHS:
        r = im.resize((w, round(w * im.height / im.width)), Image.LANCZOS)
        r.save(os.path.join(story_dir, f"{name}-{w}.avif"), "AVIF", quality=62)
        r.save(os.path.join(story_dir, f"{name}-{w}.webp"), "WEBP", quality=80, method=6)
        print(" ", name, w, os.path.getsize(os.path.join(story_dir, f"{name}-{w}.avif")) // 1024, "KB avif")


# ---------------------------------------------------------------- inside Blender

def _scene(story_dir: str, shot_name: str, out_png: str, quality: str) -> None:
    import bpy
    from mathutils import Vector

    cfg = json.load(open(os.path.join(story_dir, "story.json")))
    shot = next(s for s in cfg["shots"] if s["name"] == shot_name)
    rgb = lambda h: tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))  # noqa: E731
    lin = lambda c: tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)  # noqa: E731
    accent = lin(rgb(cfg["accent"]))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32 if quality == "preview" else cfg["render"]["samples"]
    sc.cycles.seed = cfg["render"]["seed"]
    sc.cycles.use_denoising = True
    sc.cycles.device = "GPU" if cfg["render"]["device"] == "GPU" else "CPU"
    sc.render.film_transparent = True
    sc.cycles.film_transparent_glass = True
    w, h = shot["size"]
    scale = 0.5 if quality == "preview" else 1.0
    sc.render.resolution_x, sc.render.resolution_y = int(w * scale), int(h * scale)
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard"

    def mat(name, color, rough, metal=0.0, transmission=0.0):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*color, 1)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        b.inputs["Transmission Weight"].default_value = transmission
        return m

    def slab(name, size, loc, r, m, parent=None):
        bpy.ops.mesh.primitive_cube_add(size=1)
        o = bpy.context.object
        o.name = name
        o.scale = size
        bpy.ops.object.transform_apply(scale=True)
        if r:
            bev = o.modifiers.new("bev", "BEVEL")
            bev.width, bev.segments, bev.limit_method = r, 5, "ANGLE"
        o.data.materials.append(m)
        bpy.ops.object.shade_smooth()
        if parent:
            o.parent = parent
        o.location = loc
        return o

    def image_plane(name, path, width, emissive, rough=0.6):
        img = bpy.data.images.load(path)
        aspect = img.size[0] / img.size[1]
        bpy.ops.mesh.primitive_plane_add(size=1)
        o = bpy.context.object
        o.name = name
        o.scale = (width, width / aspect, 1)
        bpy.ops.object.transform_apply(scale=True)
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.interpolation = "Cubic"
        if emissive:
            nt.nodes.remove(nt.nodes["Principled BSDF"])
            em = nt.nodes.new("ShaderNodeEmission")
            gloss = nt.nodes.new("ShaderNodeBsdfGlossy")
            gloss.inputs["Roughness"].default_value = 0.08
            gloss.inputs["Color"].default_value = (0.04, 0.04, 0.04, 1)
            add = nt.nodes.new("ShaderNodeAddShader")
            nt.links.new(tex.outputs["Color"], em.inputs["Color"])
            nt.links.new(em.outputs[0], add.inputs[0])
            nt.links.new(gloss.outputs[0], add.inputs[1])
            nt.links.new(add.outputs[0], nt.nodes["Material Output"].inputs[0])
        else:
            b = nt.nodes["Principled BSDF"]
            b.inputs["Roughness"].default_value = rough
            nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
        o.data.materials.append(m)
        return o, width / aspect

    dev = cfg["device"]
    body = mat("body", lin(rgb(dev["body"])), 0.3, metal=0.8)
    keycap = mat("keycap", lin(rgb(dev["keys"])), 0.55)
    bezel = mat("bezel", (0.008, 0.008, 0.01), 0.12)

    # laptop: base, key grid, trackpad, lid on a hinge
    W, D = 3.2, 2.2
    base = slab("base", (W, D, 0.07), (0, 0, 0.035), 0.035, body)
    kw, kd, gap = 0.19, 0.17, 0.035
    rows = [14, 14, 13, 12, 11]
    for r, n in enumerate(rows):
        row_w = n * kw + (n - 1) * gap
        for k in range(n):
            x = -row_w / 2 + kw / 2 + k * (kw + gap)
            slab(f"k{r}_{k}", (kw, kd, 0.012), (x, 0.82 - r * (kd + gap), 0.074), 0.012, keycap)
    slab("space", (kw * 5 + gap * 4, kd, 0.012), (0, 0.82 - 5 * (kd + gap), 0.074), 0.012, keycap)
    slab("pad", (1.15, 0.62, 0.003), (0, -0.66, 0.0705), 0.01, mat("pad", lin(rgb(dev["body"])), 0.22, metal=0.6))

    hinge = bpy.data.objects.new("hinge", None)
    bpy.context.collection.objects.link(hinge)
    hinge.location = (0, D / 2, 0.07)
    lid_h = 2.1
    slab("lid", (W, lid_h, 0.04), (0, -lid_h / 2, 0.02), 0.035, body, parent=hinge)
    slab("bezel", (W - 0.05, lid_h - 0.05, 0.003), (0, -lid_h / 2, -0.0015), 0.03, bezel, parent=hinge)
    screen, sh = image_plane("screen", os.path.join(ROOT, cfg["capture"]), W - 0.17, emissive=True)
    screen.parent = hinge
    screen.location = (0, -lid_h / 2 + 0.03, -0.0035)
    screen.rotation_euler = (math.pi, 0, 0)
    sm = screen.data.materials[0].node_tree.nodes
    for n in sm:
        if n.type == "EMISSION":
            n.inputs["Strength"].default_value = cfg["render"].get("screen_strength", 1.0)
    hinge.rotation_euler = (math.radians(-dev.get("open_deg", 105)), 0, 0)

    # props
    for p in cfg.get("props", []):
        if p["kind"] == "paper":
            paper, ph = image_plane("paper", os.path.join(story_dir, p["image"]), p["width"], emissive=False, rough=0.85)
            paper.location = tuple(p["at"])
            paper.rotation_euler = (0, 0, math.radians(p.get("turn", 0)))
        elif p["kind"] == "pencil":
            bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.035, depth=p["length"])
            o = bpy.context.object
            o.data.materials.append(mat("pencil", lin(rgb(p["color"])), 0.5))
            o.location = tuple(p["at"])
            o.rotation_euler = (0, math.radians(90), math.radians(p.get("turn", 0)))
        elif p["kind"] == "glass":
            g = slab("glass", tuple(p["size"]), tuple(p["at"]), 0.02,
                     mat("glass", (0.95, 0.95, 0.97), p.get("rough", 0.28), transmission=1.0))
            g.rotation_euler = tuple(math.radians(a) for a in p.get("rot", (0, 0, 0)))

    bpy.ops.mesh.primitive_plane_add(size=40)
    bpy.context.object.is_shadow_catcher = True

    def area(name, loc, energy, color, size):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.color, light.size = energy, color, size
        o = bpy.data.objects.new(name, light)
        bpy.context.collection.objects.link(o)
        o.location = loc
        o.rotation_euler = (Vector((0, 0.3, 0.6)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    L = cfg["light"]
    area("key", (-4, -5, 6), L["key"], (1.0, 0.97, 0.95), 5)
    area("rim", (5, 4, 3), L["rim"], accent, 3)
    area("fill", (4, -6, 1.5), L.get("fill", 120), accent, 4)
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.03, 0.025, 0.035, 1)
    bg.inputs["Strength"].default_value = 0.5
    sc.world = world

    cam_d = bpy.data.cameras.new("cam")
    cam_d.lens = shot["lens"]
    cam = bpy.data.objects.new("cam", cam_d)
    bpy.context.collection.objects.link(cam)
    cam.location = tuple(shot["camera"])
    cam.rotation_euler = (Vector(shot["target"]) - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    sc.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    print("RENDERED", out_png)


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401  (present only inside Blender)
    except ImportError:
        _host(sys.argv[1:])
    else:
        _scene(*sys.argv[sys.argv.index("--") + 1:])
