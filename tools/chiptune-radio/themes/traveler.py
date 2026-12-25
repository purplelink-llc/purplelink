"""A snowy mountain clearing at night: a hooded traveler rests on a log by a big campfire with a dog asleep beside them, under a crescent
moon and layered pines. Snow falls, embers rise, the dog breathes, the traveler now and then tilts their head or feeds the fire, and a
shooting star sometimes crosses. The picture is the Blender loop (blender/snowy_traveler.py, packed by scenepack.py); AMBIENT_BG=code draws
a much plainer version in code. Sound: a close fire and a light winter wind, with sparse soft synth chiptune well under them."""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageDraw

import px
import snowfx as fx
from themes import Theme, register, schedule

W, H = px.W, px.H
# loop frame at which the stick lands on the fire (scenepack.SPARKS_AT): the sound of the log settling goes there, every loop
FEED_S = 578 / fx.FPS
LOOP_S = fx.FRAMES / fx.FPS


@register
class Traveler(Theme):
    name = "traveler"
    label = "Snowy Traveler"
    thumb_lines = ("WINTER", "CAMPFIRE")
    accent = (255, 176, 70)
    fps = fx.FPS
    thumb_at = 0.1
    bg_loop = "snowy-traveler-v1"
    # synth voices only (never a "studio" entry: that would play Apple's sampled instruments)
    music = {"modes": {"major": 3, "dorian": 3, "lydian": 1, "minor": 2}, "eras": ["16bit"], "mood": (0.0, 0.06),
             "sound": {"lead": ["fm_ep", "fm_bell"], "arp": ["pluck", "fm_ep"], "pad": "warm_pad", "bass": "sub_sine", "kit": "lofi", "wet": 0.3,
                       "cut": 5200, "crackle": False, "duck": False, "risers": False, "spark": False}}
    bed = {"fire": 1.3, "crackle": 1.0, "wind": 0.14, "room": 0.4}
    bed_solo = {"fire": 1.3, "crackle": 1.0, "wind": 0.2, "room": 0.4}
    music_bed_level = 1.0
    music_level = 0.18              # the music against the longform default of 1.0: the fire leads
    lufs = -18.0                    # quieter than the other themes (-14): a resting scene
    fade_in = 1.8                   # seconds

    def __init__(self, seed, seconds, bpm_at=None, options=None):
        super().__init__(seed, seconds, bpm_at, options)
        stars = schedule(seed, seconds, {"star": (45.0, 1.4)}, margin=5.0)
        feeds = [(round(FEED_S + LOOP_S * k, 2), "settle", 3.0) for k in range(int(self.seconds // LOOP_S) + 1)
                 if FEED_S + LOOP_S * k + 3.0 <= self.seconds]
        self.events = sorted(stars + feeds)
        self._snapped: dict = {}
        self._code_bg = None

    # ---------------------------------------------------------------- shooting star
    def _star(self, img: np.ndarray, t: float, sky: np.ndarray) -> None:
        for start, kind, dur in self.events:
            if kind != "star" or not start <= t < start + dur:
                continue
            a = (t - start) / dur
            r = random.Random(int(start * 100) + self.seed)
            x0, y0, dx = r.uniform(130, 250), r.uniform(5, 22), r.choice((-1, 1)) * r.uniform(60, 95)
            for k in range(14):                                   # head first, the tail fading behind it
                u = a - k * 0.018
                if u < 0:
                    break
                x, y = int(x0 + dx * u), int(y0 + 28 * u)
                if 0 <= x < W and 0 <= y < H and sky[y, x]:
                    colour = self._snap((236, 238, 226) if k < 3 else (184, 202, 244) if k < 8 else (62, 86, 140))
                    img[y, x] = colour

    def _snap(self, rgb: tuple) -> tuple:
        if self.loop is None:
            return rgb
        if rgb not in self._snapped:
            self._snapped[rgb] = self.loop.snap(rgb)
        return self._snapped[rgb]

    # ---------------------------------------------------------------- the frame
    def frame(self, t: float) -> Image.Image:
        n = int(round(t * fx.FPS))
        if self.loop is not None:
            img = self.loop.rgb(n).copy()
            self._star(img, t, self.loop.sky(n))
            return Image.fromarray(img)
        return self._frame_code(n, t)

    def _code_background(self) -> tuple:
        if self._code_bg is None:
            g = fx.sky_gradient()
            fx.moon(g)
            im = Image.fromarray(np.round(g).astype(np.uint8))
            d = ImageDraw.Draw(im)
            d.polygon([(0, 96), (48, 52), (92, 90), (150, 46), (214, 94), (262, 58), (320, 92), (320, 110), (0, 110)], fill=(34, 50, 96))
            r = random.Random(self.seed)
            for i in range(34):                                   # a line of pines, nearer ones darker
                x, base, h = i * 10 + r.randint(-4, 4), 108 + r.randint(-3, 6), r.randint(20, 40)
                d.polygon([(x - h // 4, base), (x, base - h), (x + h // 4, base)], fill=(14, 28, 56))
            d.rectangle([0, 108, W, H], fill=(70, 92, 148))
            d.ellipse([-40, 132, 360, 240], fill=(92, 116, 172))
            sky = np.zeros((H, W), bool)
            sky[:48] = True
            self._code_bg = (np.asarray(im, dtype=np.float64), sky)
        return self._code_bg

    def _frame_code(self, n: int, t: float) -> Image.Image:
        bg, sky = self._code_background()
        img = bg.copy()
        fx.stars(img, n, sky)
        fx.snow(img, n, "far")
        fx.smoke(img, n)
        yy, xx = np.mgrid[0:H, 0:W]
        pool = np.exp(-(((xx - fx.FIRE_X) / 60.0) ** 2 + ((yy - fx.FIRE_BASE) / 26.0) ** 2))
        img += pool[..., None] * np.array((90.0, 30.0, -50.0))
        np.clip(img, 0, 255, out=img)
        im = Image.fromarray(img.astype(np.uint8))
        d = ImageDraw.Draw(im)
        d.ellipse([166, 146, 214, 160], fill=(74, 44, 36))                                              # the log
        d.polygon([(176, 150), (184, 108), (198, 112), (206, 150)], fill=(112, 34, 36))                  # the cloak
        d.ellipse([180, 92, 198, 114], fill=(74, 22, 30))                                                # the hood
        d.rectangle([181, 101, 185, 108], fill=(176, 112, 88))
        breath = 1 if (n % 60) < 30 else 0
        d.ellipse([208, 144 - breath, 244, 162], fill=(168, 92, 44))                                     # the dog
        d.ellipse([204, 150, 218, 162], fill=(214, 122, 58))
        d.line([(100, 148), (146, 138)], fill=(52, 30, 24), width=5)
        d.line([(100, 138), (146, 148)], fill=(52, 30, 24), width=5)
        img = np.asarray(im, dtype=np.float64).copy()
        rgb, a = fx.flame(n)
        img = img * (1 - a[..., None]) + rgb * a[..., None]
        fx.embers(img, n)
        fx.snow(img, n, "mid")
        fx.snow(img, n, "near")
        self._star(img, t, sky)
        return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
