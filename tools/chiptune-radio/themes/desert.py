"""A night in the desert: a traveller leans back against a resting camel beside a big fire, a glass of tea in hand, under the Milky Way. At
seeded, irregular times the traveller sips the tea or lays their head back to look at the stars (now and then one falls), and the camel turns
its head and chews, or flicks an ear and blinks. The picture is the Blender loop (blender/desert_camp.py, packed by desertpack.py) with the
actions pasted over it from the loop's actions.npz; AMBIENT_BG=code draws a much plainer version in code, without the actions. Sound: real
recordings of a fire, wind in the mountains and night crickets, with sparse soft synth chiptune under them."""
from __future__ import annotations

import bisect
import random

import numpy as np
from PIL import Image, ImageDraw

import bgloop
import desertcomps
import desertpack
import px
import recbed
import snowfx as fx
from themes import Theme, register

W, H = px.W, px.H
# seconds from one action of a kind to the next of the same kind
GAPS = {"sip": (45.0, 80.0), "gaze": (70.0, 130.0), "chew": (40.0, 75.0), "ear": (25.0, 55.0)}
# the loop frames of the first of each: the tea at 4 s, the ear at 15 s, the sky at 28 s, the chewing at 46 s
OPENING = {"sip": 60, "ear": 225, "gaze": 420, "chew": 690}
LANES = (("sip", "gaze"), ("chew", "ear"))      # the traveller and the camel each do one thing at a time, but not in turns
APART = 4.0                                     # seconds of rest between two actions of the same one
HORIZON_S = 4 * 3600.0                          # planned this far whatever the length, so a preview is the start of the full video
STAR_AFTER = 2.0                                # seconds into a look at the sky
STAR_SHARE = 0.6                                # of the looks after the first that have a shooting star
STAR_S = 1.1                                    # seconds it takes to cross
STAR_COLOUR = np.array((226.0, 232.0, 255.0))


@register
class Desert(Theme):
    name = "desert"
    label = "Desert Camp"
    thumb_lines = ("DESERT", "CAMPFIRE")
    thumb_crop = (0, 0, 320)        # no text on the thumbnail, and the whole art: the rock and the camel are at its two edges
    accent = (255, 190, 90)
    fps = fx.FPS
    thumb_at = 1098.31 / 10800   # of the 3-hour video: a tall flame, everyone at rest
    bg_loop = desertpack.NAME
    # synth voices only (never a "studio" entry: that would play Apple's sampled instruments)
    music = {"modes": {"major": 3, "lydian": 2, "dorian": 2, "mixolydian": 1}, "eras": ["16bit"], "mood": (0.0, 0.06),
             "sound": {"lead": ["fm_bell", "fm_ep"], "arp": ["fm_ep", "pluck"], "pad": "warm_pad", "bass": "sub_sine", "kit": "lofi", "wet": 0.34,
                       "cut": 5000, "crackle": False, "duck": False, "risers": False, "spark": False}}
    bed: dict = {}                  # nothing synthesised
    # the balance of the approved sample (desert_samples.py, C)
    recorded = (recbed.Layer("campfire", -21.0, (15.0, 35.0), 3.0),
                recbed.Layer("desert-wind", -27.0, (20.0, 45.0), 4.0),
                recbed.Layer("night-crickets", -33.0, (20.0, 40.0), 3.0))
    lufs = -19.5
    fade_in = 1.8
    limit_db = -2.5

    def __init__(self, seed, seconds, bpm_at=None, options=None):
        super().__init__(seed, seconds, bpm_at, options)
        self.actions = self._plan(seed)                        # [(first frame, kind)], in order
        self.stars = self._stars(seed)                         # [first frame of a shooting star]
        self.events = sorted((round(start / fx.FPS, 2), kind, round(desertpack.CLIPS[kind][0] / fx.FPS, 2)) for start, kind in self.actions)
        self._clips = None
        self._code_bg = None

    def _plan(self, seed: int) -> list:
        """Each kind walks forward by its own random gaps and takes the baked start nearest each time that is clear of everything the same
        one (traveller or camel) already does."""
        out = []
        for lane_no, lane in enumerate(LANES):
            taken: list = []                                   # (first frame, one past the last)

            def clear(s: int, length: int) -> bool:
                gap = APART * fx.FPS
                return all(s + length + gap <= a or s >= b + gap for a, b in taken)

            for i, kind in enumerate(lane):
                rng = random.Random(seed * 911 + 13 + 10 * lane_no + i)
                length = desertpack.CLIPS[kind][0]
                start = OPENING[kind]
                while start / fx.FPS < HORIZON_S:
                    if clear(start, length):
                        out.append((start, kind))
                        taken.append((start, start + length))
                    want = start + rng.uniform(*GAPS[kind]) * fx.FPS
                    low = start + GAPS[kind][0] * fx.FPS
                    k = int(want // fx.FRAMES)
                    choices = [j * fx.FRAMES + s for j in (k - 1, k, k + 1, k + 2) for s in desertpack.CLIP_STARTS[kind]]
                    start = min((c for c in choices if c >= low and clear(c, length)), key=lambda c: abs(c - want))
        return sorted((s, kind) for s, kind in out if (s + desertpack.CLIPS[kind][0]) / fx.FPS <= self.seconds - 3.0)

    def _stars(self, seed: int) -> list:
        rng = random.Random(seed * 577 + 5)
        looks = [s for s, kind in self.actions if kind == "gaze"]
        return [s + int(STAR_AFTER * fx.FPS) for i, s in enumerate(looks) if rng.random() < STAR_SHARE or i == 0]

    def actions_at(self, n: int) -> list:
        """[(kind, first frame)] of the actions showing at frame n: none, one, or the traveller's and the camel's together."""
        i = bisect.bisect_right(self.actions, (n, "~"))
        return [(kind, start) for start, kind in self.actions[max(0, i - 4):i] if n < start + desertpack.CLIPS[kind][0]]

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

    def _shoot(self, img: np.ndarray, n: int, sky: np.ndarray) -> None:
        """A shooting star over the open sky (never over the rock, the hill or the camel)."""
        i = bisect.bisect_right(self.stars, n) - 1
        if i < 0 or n - self.stars[i] >= STAR_S * fx.FPS:
            return
        u = (n - self.stars[i]) / (STAR_S * fx.FPS)
        x0, y0, dx, dy = 196.0, 9.0, -76.0, 30.0
        fade = min(1.0, 4 * u, 3 * (1 - u))
        for k in range(22):                                    # the head first, its tail behind it
            v = u - k * 0.012
            if v < 0:
                break
            x, y = int(round(x0 + dx * v)), int(round(y0 + dy * v))
            if 0 <= x < W and 0 <= y < H and sky[y, x]:
                a = fade * (1 - k / 22) ** 1.5
                img[y, x] = np.clip(img[y, x] + (STAR_COLOUR - img[y, x]) * a, 0, 255)

    def frame(self, t: float) -> Image.Image:
        n = int(round(t * fx.FPS))
        if self.loop is not None:
            img = self.loop.rgb(n).copy()
            self._act(img, n)
            self._shoot(img, n, self.loop.depth[n % fx.FRAMES] == 255)
            return Image.fromarray(img)
        return self._frame_code(n)

    def _frame_code(self, n: int) -> Image.Image:
        if self._code_bg is None:
            comp = desertcomps.COMPS["a"]
            img, _ = desertpack.sky(comp)
            desertpack.mesa(img, comp)
            im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
            d = ImageDraw.Draw(im)
            d.rectangle([0, 120, W, H], fill=(112, 64, 40))                                        # sand
            d.polygon([(0, 0), (30, 6), (60, 90), (66, 180), (0, 180)], fill=(92, 36, 22))         # the rock
            d.ellipse([200, 112, 292, 156], fill=(150, 98, 52))                                    # the camel
            d.rectangle([270, 66, 280, 130], fill=(150, 98, 52))
            d.polygon([(150, 154), (192, 108), (206, 116), (182, 154)], fill=(40, 52, 130))        # the traveller
            d.ellipse([190, 94, 206, 110], fill=(214, 140, 80))
            self._code_bg = np.asarray(im, dtype=np.float64)
        img = self._code_bg.copy()
        fc, fd = desertcomps.COMPS["a"]["fire"]
        base = desertcomps.HORIZON + 630.0 / fd
        rgb, a = fx.flame(n % fx.FRAMES, fc, base, *desertcomps.COMPS["a"]["flame"])
        img = img * (1 - a[..., None]) + rgb * a[..., None]
        fx.embers(img, n % fx.FRAMES, fc, base - 6)
        self._shoot(img, n, np.broadcast_to((np.arange(H) < 80)[:, None], (H, W)))
        return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
