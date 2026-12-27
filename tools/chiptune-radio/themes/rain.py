"""A rainy night in the forest: a traveling musician sits out the weather under a rock overhang beside a big fire, a fox asleep on the other
side of it and a lute standing against the pack. At seeded, irregular times the musician tips back the hat to watch the rain, strums the lute
softly and puts it back, or feeds the fire, and the fox flicks an ear or wakes, yawns and settles again. The picture is the Blender loop
(blender/rain_musician.py, packed by rainpack.py) with the actions pasted over it from the loop's actions.npz; AMBIENT_BG=code draws a much
plainer version in code, without the actions. Sound: real recordings of the fire, of steady rain in the forest and of close drops on a roof, with sparse soft
synth chiptune under them (the lute is silent; there are no cave drips)."""
from __future__ import annotations

import bisect
import random

import numpy as np
from PIL import Image, ImageDraw

import bgloop
import px
import rainpack
import recbed
import snowfx as fx
from themes import Theme, register

W, H = px.W, px.H
# seconds from one action of a kind to the next of the same kind
GAPS = {"look": (200.0, 420.0), "strum": (320.0, 640.0), "feed": (260.0, 520.0), "ear": (60.0, 160.0), "wake": (420.0, 800.0)}
# the loop frames of the first of each: the hat and the fox's ear together at 40 s, then 95 s the fire, 152 s the lute, 243 s the fox awake
OPENING = {"look": 600, "ear": 615, "feed": 1425, "strum": 2280, "wake": 3645}
LANES = (("look", "feed", "strum"), ("wake", "ear"))       # the musician and the fox each do one thing at a time, but not in turns
APART = 4.0                                                # seconds of rest between two actions of the same one


@register
class Rain(Theme):
    name = "rain"
    label = "Rainy Camp"
    thumb_lines = ("RAINY", "CAMPFIRE")
    thumb_crop = (0, 0, 320)        # no text on the thumbnail, and the whole art: the fox and the lute are at its two edges
    accent = (255, 196, 70)
    fps = fx.FPS
    thumb_at = 0.1
    bg_loop = rainpack.NAME
    # synth voices only (never a "studio" entry: that would play Apple's sampled instruments)
    music = {"modes": {"major": 3, "lydian": 2, "dorian": 2, "mixolydian": 1}, "eras": ["16bit"], "mood": (0.0, 0.06),
             "sound": {"lead": ["fm_bell", "fm_ep"], "arp": ["fm_ep", "pluck"], "pad": "warm_pad", "bass": "sub_sine", "kit": "lofi", "wet": 0.34,
                       "cut": 5000, "crackle": False, "duck": False, "risers": False, "spark": False}}
    bed: dict = {}                  # nothing synthesised
    # the fires with their two recognisable pops turned down, as on the beach, and the four bigger drops of the forest rain likewise: each
    # would be noticed every time its window came round
    recorded = (recbed.Layer("fire-close", -21.0, (8.0, 16.0), 2.5, soften=((64.45, 3.0), (78.73, 7.0))),
                recbed.Layer("campfire", -21.0, (15.0, 35.0), 3.0),
                recbed.Layer("rain-forest", -24.0, (12.0, 26.0), 3.0, soften=((17.78, 5.0), (68.94, 5.0), (98.25, 6.0), (144.54, 5.0))),
                recbed.Layer("rain-close", -25.0, (18.0, 40.0), 3.0))
    lufs = -19.5
    fade_in = 1.8
    limit_db = -2.5

    def __init__(self, seed, seconds, bpm_at=None, options=None):
        super().__init__(seed, seconds, bpm_at, options)
        self.actions = self._plan(seed)                        # [(first frame, kind)], in order
        events = []
        for start, kind in self.actions:
            if kind == "feed":                                 # heard as the log settling
                events.append((round((start + rainpack.rainpose.SPARKS_AT) / fx.FPS, 2), "settle", 3.0))
            else:
                events.append((round(start / fx.FPS, 2), kind, round(rainpack.CLIPS[kind][0] / fx.FPS, 2)))
        self.events = sorted(events)
        self._clips = None
        self._code_bg = None

    def _plan(self, seed: int) -> list:
        """Each kind walks forward by its own random gaps and takes the baked start nearest each time that is clear of everything the same
        one (musician or fox) already does."""
        out = []
        for lane_no, lane in enumerate(LANES):
            taken: list = []                                   # (first frame, one past the last)

            def clear(s: int, length: int) -> bool:
                gap = APART * fx.FPS
                return all(s + length + gap <= a or s >= b + gap for a, b in taken)

            for i, kind in enumerate(lane):
                rng = random.Random(seed * 911 + 13 + 10 * lane_no + i)
                length = rainpack.CLIPS[kind][0]
                start = OPENING[kind]
                while (start + length) / fx.FPS <= self.seconds - 3.0:
                    if clear(start, length):
                        out.append((start, kind))
                        taken.append((start, start + length))
                    want = start + rng.uniform(*GAPS[kind]) * fx.FPS
                    low = start + GAPS[kind][0] * fx.FPS
                    k = int(want // fx.FRAMES)
                    choices = [j * fx.FRAMES + s for j in (k - 1, k, k + 1, k + 2) for s in rainpack.CLIP_STARTS[kind]]
                    start = min((c for c in choices if c >= low and clear(c, length)), key=lambda c: abs(c - want))
        return sorted(out)

    def actions_at(self, n: int) -> list:
        """[(kind, first frame)] of the actions showing at frame n: none, one, or the musician's and the fox's together."""
        i = bisect.bisect_right(self.actions, (n, "~"))
        return [(kind, start) for start, kind in self.actions[max(0, i - 4):i] if n < start + rainpack.CLIPS[kind][0]]

    def _act(self, img: np.ndarray, n: int) -> None:
        hits = self.actions_at(n)
        if not hits:
            return
        if self._clips is None:
            path = bgloop.path(self.loop.name) / "actions.npz"
            if bgloop._sha(path) != self.loop.manifest.get("actions_sha256"):
                raise ValueError(f"background loop {self.loop.name!r}: actions.npz does not match its manifest's sha256")
            z = np.load(path)
            self._clips = {k: z[k] for k in z.files}
        rest = img.copy()
        for kind, start in hits:
            y0, y1, x0, x1 = self._clips[f"{kind}_box"]
            clip = self.loop.palette[self._clips[f"{kind}_{start % fx.FRAMES}"][n - start]]
            # only what the action changes, so that two clips whose boxes overlap do not put each other back to rest
            moved = (clip != rest[y0:y1, x0:x1]).any(-1)
            img[y0:y1, x0:x1][moved] = clip[moved]

    def frame(self, t: float) -> Image.Image:
        n = int(round(t * fx.FPS))
        if self.loop is not None:
            img = self.loop.rgb(n).copy()
            self._act(img, n)
            return Image.fromarray(img)
        return self._frame_code(n)

    def _frame_code(self, n: int) -> Image.Image:
        if self._code_bg is None:
            im = Image.fromarray(np.clip(rainpack.sky(), 0, 255).astype(np.uint8))
            d = ImageDraw.Draw(im)
            d.rectangle([0, 118, W, H], fill=(48, 36, 32))                                         # ground
            d.polygon([(0, 0), (W, 0), (W, 180), (214, 180), (212, 68), (168, 14), (60, 7), (0, 24)], fill=(28, 24, 28))   # the rock
            d.polygon([(228, 140), (234, 92), (254, 92), (270, 140)], fill=(62, 156, 134))         # the musician
            d.ellipse([234, 76, 252, 96], fill=(228, 158, 116))
            d.ellipse([228, 70, 262, 82], fill=(206, 140, 70))
            d.ellipse([28, 130, 70, 146], fill=(206, 84, 30))                                      # the fox
            self._code_bg = np.asarray(im, dtype=np.float64)
        img = self._code_bg.copy()
        wet = np.zeros((H, W), bool)
        wet[24:rainpack.RAIN_FLOOR, 20:196] = True
        rainpack.rain(img, wet, np.full((H, W), 100.0), n % fx.FRAMES)
        cx, base, height, hw = rainpack.COMP["fire"]
        rgb, a = fx.flame(n % fx.FRAMES, cx, base, height, hw)
        img = img * (1 - a[..., None]) + rgb * a[..., None]
        fx.embers(img, n % fx.FRAMES, cx, base - 6)
        return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
