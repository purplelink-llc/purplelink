#!/usr/bin/env python3
"""One PNG with a row per Short: the hook, the solve beat and the end. usage: contact-sheet.py <shorts dir> <out.png>
Each short-0N/out holds L2dDashTall.mp4, track.json and checks.json. Needs Pillow (use ~/.purplelink/chess-host/venv)."""
import json, subprocess, sys, os, glob, tempfile
from PIL import Image, ImageDraw, ImageFont
root, out = sys.argv[1], sys.argv[2]
W, H, PAD, HEAD = 270, 480, 14, 34
rows = []
tmp = tempfile.mkdtemp(prefix="contact-")
def frame(mp4, ts, name):
    f = os.path.join(tmp, name + ".png")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{ts:.3f}", "-i", mp4, "-frames:v", "1", "-vf", f"scale={W}:{H}", f], check=True)
    return Image.open(f).convert("RGB")
for d in sorted(glob.glob(os.path.join(root, "short-0*"))):
    mp4 = os.path.join(d, "out", "L2dDashTall.mp4"); tj = os.path.join(d, "out", "track.json"); ck = os.path.join(d, "out", "checks.json")
    if not (os.path.exists(mp4) and os.path.exists(tj)): continue
    t = json.load(open(tj))
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp4], capture_output=True, text=True).stdout)
    n = os.path.basename(d)[-1]
    status = "PASS" if os.path.exists(ck) and json.load(open(ck))["pass"] else "NOT PASSING"
    rows.append((f"{os.path.basename(d)}  {t['analysis']['id']}  {' '.join(t['meta']['headline'])}  {dur:.0f}s  {status}",
                 [frame(mp4, 0.6, n + "a"), frame(mp4, float(t["revealAt"]) + 1.4, n + "b"), frame(mp4, dur - 0.4, n + "c")]))
cols = 3
sheet = Image.new("RGB", (PAD + cols * (W + PAD), PAD + len(rows) * (HEAD + H + PAD)), (18, 20, 26)); dr = ImageDraw.Draw(sheet)
try: font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 20)
except Exception: font = ImageFont.load_default()
for r, (label, ims) in enumerate(rows):
    y = PAD + r * (HEAD + H + PAD); dr.text((PAD, y + 6), label, fill=(233, 230, 223), font=font)
    for c, im in enumerate(ims): sheet.paste(im, (PAD + c * (W + PAD), y + HEAD))
sheet.save(out); print(out, sheet.size)
