"""A snowy mountain clearing at night: a hooded traveler rests on a log by a big campfire with a dog asleep beside them, under a crescent
moon and layered pines. Snow falls, embers rise and the dog breathes while the traveler rests. Every few minutes, at seeded times, the
traveler tilts their head or feeds the fire, and now and then a shooting star crosses while they look up. The picture is the Blender loop
(blender/snowy_traveler.py, packed by scenepack.py) with the actions pasted over it from the loop's actions.npz; AMBIENT_BG=code draws a
much plainer version in code, without the actions. Sound: real recordings of a close fire and a light winter wind (recbed.py; nothing in them is
synthesised), with sparse soft synth chiptune about 14 dB under them."""
from __future__ import annotations

import bisect
import math
import random

import numpy as np
from PIL import Image, ImageDraw

import bgloop
import px
import scenepack
import snowfx as fx
from recbed import Layer
from themes import Theme, register

W, H = px.W, px.H
# seconds from one feeding to the next, and from one head tilt to the next (a little more often); a shooting star comes with few tilts
FEED_GAP = (245.0, 535.0)
TILT_GAP = (170.0, 330.0)
STAR_CHANCE = 0.2
OPENING_TILT, OPENING_FEED = 195, 570      # loop frames: 13 s and 38 s, the opening minute the owner approved
APART = 20.0                               # seconds: a tilt this close to a feeding moves on


@register
class Traveler(Theme):
    name = "traveler"
    label = "Snowy Traveler"
    thumb_lines = ("WINTER", "CAMPFIRE")
    accent = (255, 176, 70)
    fps = fx.FPS
    thumb_at = 0.1
    bg_loop = "snowy-traveler-v2"
    # synth voices only (never a "studio" entry: that would play Apple's sampled instruments)
    music = {"modes": {"major": 3, "dorian": 3, "lydian": 1, "minor": 2}, "eras": ["16bit"], "mood": (0.0, 0.06),
             "sound": {"lead": ["fm_ep", "fm_bell"], "arp": ["pluck", "fm_ep"], "pad": "warm_pad", "bass": "sub_sine", "kit": "lofi", "wet": 0.3,
                       "cut": 5200, "crackle": False, "duck": False, "risers": False, "spark": False}}
    bed = {}                                  # no synthesised ambience: the recordings below are the whole bed
    # two pops of the close fire, the loudest of the whole bed, came back often enough to be recognised
    recorded = (Layer("fire-close", -21.0, (8, 16), 2.5, soften=((64.45, 3.0), (78.73, 7.0))), Layer("campfire", -21.0, (15, 35), 3.0),
                Layer("wind-winter", -30.0, (30, 60), 6.0, lull=True))
    lufs = -20.0                    # quieter than the other themes (-14): a resting scene
    fade_in = 1.8                   # seconds
    limit_db = -2.5                 # the mux limiter's ceiling (oversampled for recordings); lowered if the file's true peak passes -1 dBTP

    def __init__(self, seed, seconds, bpm_at=None, options=None):
        super().__init__(seed, seconds, bpm_at, options)
        self.actions = self._plan(random.Random(seed * 911 + 13))      # [(first frame, kind)], in order
        self._starts = [a[0] for a in self.actions]
        stars = random.Random(seed * 911 + 29)
        events = []
        for start, kind in self.actions:
            if kind == "feed":
                events.append((round((start + scenepack.SPARKS_AFTER) / fx.FPS, 2), "settle", 3.0))
            else:
                events.append((round(start / fx.FPS, 2), "tilt", round(scenepack.CLIPS["tilt"][0] / fx.FPS, 2)))
                if start == OPENING_TILT or stars.random() < STAR_CHANCE:
                    events.append((round(start / fx.FPS + 0.4, 2), "star", 1.4))
        self.events = sorted(events)
        self._clips = None
        self._snapped: dict = {}
        self._code_bg = None

    # ---------------------------------------------------------------- the actions
    def _snap_start(self, kind: str, t: float) -> int:
        """The frame nearest t seconds at which a clip of this kind was baked."""
        f = t * fx.FPS
        k = int(f // fx.FRAMES)
        return min((j * fx.FRAMES + s for j in (k - 1, k, k + 1) if j >= 0 for s in scenepack.CLIP_STARTS[kind]), key=lambda x: abs(x - f))

    def _plan(self, rng: random.Random) -> list:
        def fits(start: int, kind: str) -> bool:
            return (start + scenepack.CLIPS[kind][0]) / fx.FPS <= self.seconds - 3.0

        feeds, start = [], OPENING_FEED
        while fits(start, "feed"):
            feeds.append(start)
            start = self._snap_start("feed", start / fx.FPS + rng.uniform(*FEED_GAP))
        tilts, start = [], OPENING_TILT
        while fits(start, "tilt"):
            tilts.append(start)
            t = start / fx.FPS + rng.uniform(*TILT_GAP)
            while any(abs(t - f / fx.FPS) < APART for f in feeds):
                t += APART
            start = self._snap_start("tilt", t)
        return sorted([(s, "feed") for s in feeds] + [(s, "tilt") for s in tilts])

    def action_at(self, n: int) -> tuple | None:
        """(kind, first frame) of the action showing at frame n, or None while the traveler rests."""
        i = bisect.bisect_right(self._starts, n) - 1
        if i >= 0:
            start, kind = self.actions[i]
            if n < start + scenepack.CLIPS[kind][0]:
                return kind, start
        return None

    def _act(self, img: np.ndarray, n: int) -> None:
        hit = self.action_at(n)
        if hit is None:
            return
        kind, start = hit
        if self._clips is None:
            path = bgloop.path(self.loop.name) / "actions.npz"
            if bgloop._sha(path) != self.loop.manifest.get("actions_sha256"):
                raise ValueError(f"background loop {self.loop.name!r}: actions.npz does not match its manifest's sha256")
            z = np.load(path)
            self._clips = {k: z[k] for k in z.files}
        y0, y1, x0, x1 = self._clips[f"{kind}_box"]
        img[y0:y1, x0:x1] = self.loop.palette[self._clips[f"{kind}_{start % fx.FRAMES}"][n - start]]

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
            self._act(img, n)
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
