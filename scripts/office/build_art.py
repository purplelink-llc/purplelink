#!/usr/bin/env python3
"""Cut the painted office art into the sprites the page uses.

The sources are ChatGPT image sheets kept outside the repo (default ~/.purplelink/office/art-src):
  office-room.png              the empty office, 16:9
  office-<name>.png            one pose sheet per dog on a transparent background,
                               poses left to right: sit (typing), hand (paw up), sleep, walk
  office-ben.png               Ben's sheet: read, sip, wave

Writes web/art/*.webp and web/art/manifest.json. Needs Pillow, numpy and scipy (build time only).

  python3 scripts/office/build_art.py [--src DIR]
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent
OUT = HERE / "web" / "art"

SHEETS = {  # source name -> (breed, pose names left to right)
    "ash": ("collie", ["sit", "hand", "sleep", "walk"]),
    "vale": ("shepherd", ["sit", "hand", "sleep", "walk"]),
    "sol": ("golden", ["sit", "hand", "sleep", "walk"]),
    "wren": ("corgi", ["sit", "hand", "sleep", "walk"]),
    "ben": ("shiba", ["read", "sip", "wave"]),
}
SIT_H = 135      # scene units for a sitting dog (the scene is 1200 x 675)
SLEEP_W = 92     # a sleeping dog is fitted to the bed instead
EXPORT = 2       # pixels per scene unit in the exported sprites


def pieces(im):
    """Split a sheet into its poses by connected shape, left to right. Small bits (action marks) are dropped."""
    rgba = np.array(im)
    solid = ndimage.binary_closing(rgba[..., 3] > 40, iterations=2)
    lab, n = ndimage.label(solid)
    sizes = ndimage.sum(solid, lab, range(1, n + 1))
    keep = [i + 1 for i in range(n) if sizes[i] > 0.15 * sizes.max()]
    out = []
    for k in keep:
        mask = ndimage.binary_dilation(lab == k, iterations=3)
        ys, xs = np.nonzero(mask)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        cut = rgba[y0:y1, x0:x1].copy()
        cut[..., 3] = np.where(mask[y0:y1, x0:x1], cut[..., 3], 0)
        out.append((x0, Image.fromarray(cut)))
    return [p for _, p in sorted(out, key=lambda t: t[0])]


def anchor_x(sprite):
    """Horizontal centre of the body: mean x of the bottom third, so a raised paw does not shift the dog."""
    a = np.array(sprite.getchannel("A")) > 40
    rows = a[int(a.shape[0] * 0.66):]
    xs = np.nonzero(rows)[1]
    return float(xs.mean()) if len(xs) else sprite.width / 2


def export(sprite, scale, name, manifest):
    w, h = sprite.width * scale, sprite.height * scale
    img = sprite.resize((max(1, round(w * EXPORT)), max(1, round(h * EXPORT))), Image.LANCZOS)
    img.save(OUT / f"{name}.webp", "WEBP", quality=88, method=6)
    manifest[name] = {"w": round(w, 1), "h": round(h, 1), "ax": round(anchor_x(sprite) * scale, 1)}


def portrait(sprite, name):
    """Head and shoulders from the sitting pose, square, for the roster and the panel."""
    a = np.array(sprite.getchannel("A")) > 40
    top = a[: int(a.shape[0] * 0.45)]
    cx = int(np.nonzero(top)[1].mean())
    side = int(sprite.height * 0.62)
    box = (cx - side // 2, 0, cx + side // 2, side)
    sq = Image.new("RGBA", (side, side))
    sq.paste(sprite.crop(box), (0, 0))
    sq.resize((160, 160), Image.LANCZOS).save(OUT / f"portrait-{name}.webp", "WEBP", quality=88, method=6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(Path.home() / ".purplelink" / "office" / "art-src"))
    src = Path(ap.parse_args().src)
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}
    room = Image.open(src / "office-room.png").convert("RGB")
    room.save(OUT / "room.webp", "WEBP", quality=84, method=6)
    for who, (breed, poses) in SHEETS.items():
        parts = pieces(Image.open(src / f"office-{who}.png").convert("RGBA"))
        if len(parts) != len(poses):
            raise SystemExit(f"office-{who}.png: found {len(parts)} poses, expected {len(poses)}")
        scale = SIT_H / parts[0].height
        for pose, sprite in zip(poses, parts):
            s = SLEEP_W / sprite.width if pose == "sleep" else scale
            export(sprite, s, f"{breed}-{pose}", manifest)
        portrait(parts[0], breed)
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(f"wrote {len(manifest)} sprites, {len(SHEETS)} portraits and the room to {OUT}")


if __name__ == "__main__":
    main()
