"""A quiet beach at night: an old lighthouse keeper in a yellow oilskin rests on a driftwood log by a big driftwood bonfire with a cat asleep
beside them, a rowing boat on the sand, slow waves and a lighthouse sweeping its beam from the headland. At seeded, irregular times the keeper
feeds the fire, sips from a mug or looks out to sea, the cat flicks an ear and its tail, and now and then a ship's light passes far out. The
picture is the Blender loop (blender/beach_keeper.py, packed by beachpack.py) with the actions pasted over it from the loop's actions.npz;
AMBIENT_BG=code draws a much plainer version in code, without the actions. Sound: real recordings of two fires and of close and distant
waves (recbed.py), with sparse soft synth chiptune about 14 dB under them."""
from __future__ import annotations

import bisect
import random

import numpy as np
from PIL import Image, ImageDraw

import beachfx as bx
import beachpack
import bgloop
import px
import recbed
import snowfx as fx
from themes import Theme, register

W, H = px.W, px.H
# seconds from one action of a kind to the next of the same kind
GAPS = {"feed": (245.0, 535.0), "look": (190.0, 380.0), "sip": (100.0, 230.0), "flick": (55.0, 150.0)}
# the loop frames of the first of each: 13 s the mug, 22 s the cat, 38 s the fire, 51 s a look out to sea
OPENING = {"feed": 570, "look": 765, "sip": 195, "flick": 420}
APART = 4.0                                # seconds of rest between any two actions, so no two clips are ever pasted at once
OPENING_SHIP = 46.0                        # seconds: the first ship is already out there when the keeper first looks
SHIP_SECONDS, SHIP_CHANCE = 45.0, 0.2      # how long a ship takes to cross, and how many of the later looks have one


@register
class Keeper(Theme):
    name = "keeper"
    label = "Beach Keeper"
    thumb_lines = ("BEACH", "BONFIRE")
    thumb_crop = (24, 8)            # the thumbnail carries no text: a closer cut of the art (longform_pub.make_thumbnail)
    accent = (255, 196, 70)
    fps = fx.FPS
    thumb_at = 0.1
    bg_loop = beachpack.NAME
    # synth voices only (never a "studio" entry: that would play Apple's sampled instruments)
    music = {"modes": {"major": 3, "lydian": 2, "dorian": 2, "mixolydian": 1}, "eras": ["16bit"], "mood": (0.0, 0.06),
             "sound": {"lead": ["fm_bell", "fm_ep"], "arp": ["fm_ep", "pluck"], "pad": "warm_pad", "bass": "sub_sine", "kit": "lofi", "wet": 0.34,
                       "cut": 5000, "crackle": False, "duck": False, "risers": False, "spark": False}}
    bed: dict = {}                  # nothing synthesised: the fires and the waves are recordings
    # two single pops of the close fire would be recognised each time it comes round, so they are turned down (the traveler does the same)
    recorded = (recbed.Layer("fire-close", -21.0, (8.0, 16.0), 2.5, soften=((64.45, 3.0), (78.73, 7.0))), recbed.Layer("campfire", -21.0, (15.0, 35.0), 3.0),
                recbed.Layer("waves-close", -21.0, (20.0, 45.0), 4.0, lull=True), recbed.Layer("waves-far", -23.0, (30.0, 70.0), 6.0, lull=True))
    lufs = -19.5                    # with the recordings' own crackle peaks, louder than this means limiting them harder
    fade_in = 1.8
    limit_db = -2.5                 # the mux limiter's ceiling (oversampled for recordings); lowered if the file's true peak passes -1 dBTP

    def __init__(self, seed, seconds, bpm_at=None, options=None):
        super().__init__(seed, seconds, bpm_at, options)
        self.actions = self._plan(seed)                        # [(first frame, kind)], in order
        self._starts = [a[0] for a in self.actions]
        ships = random.Random(seed * 911 + 29)
        events, free_from = [], 0.0
        if seconds > OPENING_SHIP:                             # also in a short preview, which must show what the long video shows
            events.append((OPENING_SHIP, "ship", SHIP_SECONDS))
            free_from = OPENING_SHIP + SHIP_SECONDS
        for start, kind in self.actions:
            t = start / fx.FPS
            if kind == "feed":
                events.append((round((start + beachpack.SPARKS_AFTER) / fx.FPS, 2), "settle", 3.0))
                continue
            events.append((round(t, 2), kind, round(beachpack.CLIPS[kind][0] / fx.FPS, 2)))
            if kind == "look" and start != OPENING["look"] and ships.random() < SHIP_CHANCE:
                if t - 5.0 >= free_from and t - 5.0 + SHIP_SECONDS <= seconds:
                    events.append((round(t - 5.0, 2), "ship", SHIP_SECONDS))
                    free_from = t - 5.0 + SHIP_SECONDS
        self.events = sorted(events)
        self._clips = None
        self._snapped: dict = {}
        self._code_bg = None

    # ---------------------------------------------------------------- the actions
    def _plan(self, seed: int) -> list:
        """Each kind walks forward by its own random gaps and takes the baked start nearest each time that is clear of everything placed
        before it: feeding first, then the looks, the mug and the cat."""
        taken: list = []                                       # (first frame, one past the last), of every action so far

        def clear(s: int, length: int) -> bool:
            gap = APART * fx.FPS
            return all(s + length + gap <= a or s >= b + gap for a, b in taken)

        out = []
        for i, kind in enumerate(("feed", "look", "sip", "flick")):
            rng = random.Random(seed * 911 + 13 + i)
            length = beachpack.CLIPS[kind][0]
            start = OPENING[kind]
            while (start + length) / fx.FPS <= self.seconds - 3.0:
                if clear(start, length):
                    out.append((start, kind))
                    taken.append((start, start + length))
                want = start + rng.uniform(*GAPS[kind]) * fx.FPS
                low = start + GAPS[kind][0] * fx.FPS
                k = int(want // fx.FRAMES)
                choices = [j * fx.FRAMES + s for j in (k - 1, k, k + 1, k + 2) for s in beachpack.CLIP_STARTS[kind]]
                start = min((c for c in choices if c >= low and clear(c, length)), key=lambda c: abs(c - want))
        return sorted(out)

    def action_at(self, n: int) -> tuple | None:
        """(kind, first frame) of the action showing at frame n, or None while the keeper and the cat rest."""
        i = bisect.bisect_right(self._starts, n) - 1
        if i >= 0:
            start, kind = self.actions[i]
            if n < start + beachpack.CLIPS[kind][0]:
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

    # ---------------------------------------------------------------- the distant ship
    def _ship(self, img: np.ndarray, t: float, open_water: np.ndarray) -> None:
        # only over the cool sea and sky: a flame or spark in front of the ship stays in front (taken before the ship is painted)
        cool = img[..., 1].astype(np.int16) - img[..., 0] > 8
        for start, kind, dur in self.events:
            if kind != "ship" or not start <= t < start + dur:
                continue
            direction = random.Random(int(start * 100) + self.seed).choice((-1, 1))
            for x, y, colour, a in bx.ship((t - start) / dur, direction):
                if a > 0.05 and 0 <= x < W and open_water[y, x] and cool[y, x]:
                    under = img[y, x].astype(np.float64)
                    img[y, x] = self._snap(tuple(int(v) for v in np.round(under + (np.array(colour) - under) * a)))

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
            self._ship(img, t, self.loop.sky(n))
            return Image.fromarray(img)
        return self._frame_code(n, t)

    def _code_background(self) -> tuple:
        if self._code_bg is None:
            r0 = np.full(W, 100.0)
            yy = np.arange(H)[:, None]
            sky = np.broadcast_to(yy < bx.HORIZON, (H, W)).copy()
            sky[36:bx.HORIZON, :100] = False                                        # the headland
            ground = np.broadcast_to(yy >= 92, (H, W)).copy()
            self._code_bg = (r0, sky, ground, np.broadcast_to(yy < r0[None, :], (H, W)))
        return self._code_bg

    def _frame_code(self, n: int, t: float) -> Image.Image:
        r0, sky, ground, water = self._code_background()
        img = bx.background(n, r0, sky)
        im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        d.polygon([(0, 46), (30, 46), (70, 58), (100, 71), (0, 71)], fill=(20, 46, 48))        # headland
        d.rectangle([37, 22, 43, 47], fill=(188, 190, 174))                                    # lighthouse
        d.rectangle([0, 101, W, H], fill=(150, 118, 86))                                       # sand
        img = np.asarray(im, dtype=np.float64).copy()
        bx.shore(img, n, r0, ground)
        bx.beam(img, n, sky)
        im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        d.ellipse([66, 126, 146, 142], fill=(122, 92, 68))                                     # the log
        d.polygon([(94, 134), (102, 88), (122, 88), (126, 122), (146, 140), (134, 142), (118, 130)], fill=(214, 164, 24))       # the keeper
        d.ellipse([106, 66, 122, 90], fill=(206, 208, 204))
        d.rectangle([106, 64, 122, 71], fill=(168, 56, 46))
        breath = 1 if (n % 60) < 30 else 0
        d.ellipse([34, 126 - breath, 72, 144], fill=(88, 90, 104))                             # the cat
        d.polygon([(64, 130), (66, 122), (70, 130)], fill=(48, 48, 60))
        d.polygon([(220, 100), (312, 94), (300, 120), (240, 122)], fill=(150, 150, 136))       # the boat
        d.line([(170, 146), (214, 134)], fill=(52, 30, 24), width=5)
        d.line([(170, 134), (222, 146)], fill=(52, 30, 24), width=5)
        img = np.asarray(im, dtype=np.float64).copy()
        rgb, a = fx.flame(n, bx.FIRE_X, bx.FIRE_BASE, bx.FLAME_H, bx.FLAME_HW)
        bx.fire_light(img)
        img = img * (1 - a[..., None]) + rgb * a[..., None]
        fx.embers(img, n, bx.FIRE_X, bx.FIRE_BASE)
        out = np.clip(img, 0, 255).astype(np.uint8)
        self._ship(out, t, sky | water)
        return Image.fromarray(out)
