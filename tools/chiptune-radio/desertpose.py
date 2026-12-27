"""How the desert camp moves: the traveller's and the camel's poses, shared by blender/desert_camp.py (which renders each one) and
desertpack.py (which plays them). Plain numbers and no imports, so Blender's Python can read it.

A pose is a dict of numbers: sip 0..1 lifts the glass to the mouth, gaze 0..1 tips the head back to the sky; the camel turns its head
(turn), chews (jaw), flicks its near ear (ear) and blinks. An action is a list of (frame, changes) keys, eased between keys, with a new
pose every STEP frames, so equal poses are rendered once. Breathing moves the traveller's chest and the camel's head and neck only, so
that the two never change the same pixels."""
from __future__ import annotations

FPS = 15
GLASS, RIM = (0.9424, 0.3535, 0.0503), (0.4146, 0.1245, 0.0175)     # the glass of tea, unlit, in the renderer's linear values
SIP_TILT, GAZE_TIP = 58.0, 30.0             # degrees: the glass at the lips; the head, on top of its tip at rest
STEP = 3                                    # frames a pose is held
BREATHS = 2
BREATH_FRAMES = {"who": 75, "camel": 90}    # both divide the 900-frame loop

WHO = dict(breath=0, sip=0.0, gaze=0.0)
CAMEL = dict(breath=0, turn=0.0, jaw=0.0, ear=0.0, blink=0)
REST = {"who": WHO, "camel": CAMEL}
STEPPED = {"breath", "blink", "jaw"}        # taken from the last key, never interpolated

SIP = [(0, {}), (18, dict(sip=1.0)), (45, dict(sip=1.0)), (66, {}), (75, {})]
GAZE = [(0, {}), (24, dict(gaze=1.0)), (108, dict(gaze=1.0)), (135, {})]
_side, _chew = dict(turn=1.0), dict(turn=1.0, jaw=1.0)
CHEW = [(0, {}), (18, _side)] + [(f, _chew if (f - 24) // 6 % 2 == 0 else _side) for f in range(24, 96, 6)] + [(96, _side), (117, {}), (120, {})]
EAR = [(0, {}), (3, dict(ear=1.0)), (9, {}), (12, dict(ear=1.0)), (18, {}), (27, dict(blink=1)), (33, {}), (42, dict(blink=1)), (48, {}), (60, {})]

# kind: (whose it is, length in frames, keys)
ACTIONS = {"sip": ("who", 75, SIP), "gaze": ("who", 135, GAZE), "chew": ("camel", 120, CHEW), "ear": ("camel", 60, EAR)}


def pose(kind: str, k: int) -> dict:
    """The pose at frame k of an action."""
    group, length, keys = ACTIONS[kind]
    base = REST[group]
    k = max(0, min(k - k % STEP, length))
    i = max(j for j, key in enumerate(keys) if key[0] <= k)
    f0, c0 = keys[i]
    f1, c1 = keys[min(i + 1, len(keys) - 1)]
    a, b = {**base, **c0}, {**base, **c1}
    f = 0.0 if f1 == f0 else (k - f0) / (f1 - f0)
    f = f * f * (3 - 2 * f)
    return {key: a[key] if key in STEPPED else a[key] + (b[key] - a[key]) * f for key in base}


def drink(p: dict) -> float:
    """0..1 over the last part of the way to the mouth, where the glass and the head tip."""
    return max(0.0, (p["sip"] - 0.7) / 0.3)


def idle(group: str, n: int) -> dict:
    every = BREATH_FRAMES[group]
    return {**REST[group], "breath": 1 if 0.35 <= (n % every) / every < 0.85 else 0}


def name(group: str, p: dict) -> str:
    """The file a pose is rendered to: the same numbers give the same name."""
    text = "|".join(f"{k}={round(float(p[k]), 2)}" for k in sorted(p))
    h = 14695981039346656037
    for c in text.encode():
        h = ((h ^ c) * 1099511628211) % (1 << 64)
    return f"{group}-{h:016x}"


def every_pose() -> dict:
    """{file name: (group, pose)} of everything the loop and its actions show."""
    out = {}
    for group, rest in REST.items():
        for b in range(BREATHS):
            p = {**rest, "breath": b}
            out[name(group, p)] = (group, p)
    for kind, (group, length, _) in ACTIONS.items():
        for k in range(0, length, STEP):
            p = pose(kind, k)
            out[name(group, p)] = (group, p)
    return out
