"""How the rainy-forest scene moves: the musician's and the fox's poses, shared by blender/rain_musician.py (which renders each one) and
rainpack.py (which plays them). Plain numbers and no imports, so Blender's Python can read it.

A pose is a dict of numbers. The musician's x is in art px from the hip towards the fire and y up from the ground (the scene's own units);
dy is depth, negative towards the viewer. An action is a list of (frame, changes) keys; values are interpolated between keys and a new pose
is taken every STEP frames, so equal poses are rendered once."""
from __future__ import annotations

FPS = 15
STEP = 3                                    # frames a pose is held
BREATHS = 4
WHO_BREATH, FOX_BREATH = 75, 60             # frames per breath; both divide the 900-frame loop

WHO = dict(breath=0, nel=(1.0, 27.0), nhand=(15.0, 42.0), ndy=-0.44, fel=(7.0, 30.0), fhand=(20.0, 42.0), fdy=-0.02,
           yaw=55.0, pitch=0.0, eyes=0, hat=0.0, mug=(20.0, 44.0, -0.42),
           lute=(303.0, 0.0, -0.20, 17.0),                  # art column, art rows above the ground, depth from the musician, lean
           stick=(0.0, 0.0, 0.0, 0.0, 0))                   # x, y, dy, angle, shown
FOX = dict(breath=0, ear=0.0, lift=0.0, eyes=0, yawn=0.0)
STEPPED = {"eyes", "breath"}                # taken from the last key, never interpolated

# The vertical Short (rainshort.py, blender/rain_short.py): a tall window of the same art grid, columns left..left+cols and rows top..top+rows,
# enlarged `scale` times to 1080x1920, and what has to move to fit it. fire: (column, metres); flame: (height, half width); fox: (column, metres,
# facing). Rows above 0 are sky and rock the wide picture never shows.
VERT = dict(cols=216, rows=384, scale=5, left=92, top=-101, fire=(136.0, 8.6), flame=(96.0, 39.0), fox=(132.0, 5.2, 1), lute_col=292.0,
            opening=[(-20, 186), (-20, -6), (60, -34), (110, -52), (165, -40), (198, -6), (213, 68), (218, 108), (214, 186)],
            lip=[(60, -33), (110, -51), (165, -39), (198, -5), (212, 68)],
            trees=[(110, 20.0, 170)], rock_rows=(-130, 175),
            ground_from=2.4)                            # metres: the tall frame sees ground nearer the camera than the wide one


def vertical() -> None:
    """Moves the lute in for the narrow frame. Called once by each of the two processes that make the Short; the wide picture never calls it."""
    WHO["lute"] = (VERT["lute_col"],) + WHO["lute"][1:]

_brim = dict(nel=(12.0, 46.0), nhand=(7.0, 64.0), ndy=-1.10)
_up = dict(yaw=14.0, pitch=15.0, hat=14.0, eyes=1)
_rest = dict(nel=(1.0, 27.0), nhand=(15.0, 42.0), ndy=-0.44)
_neutral_head = dict(yaw=55.0, pitch=0.0, hat=0.0, eyes=0)
LOOK = [(0, {}), (9, dict(nel=(9.0, 34.0), nhand=(14.0, 52.0), ndy=-0.90)), (18, _brim), (30, {**_brim, **_up}), (39, {**_brim, **_up}),
        (48, dict(nel=(9.0, 34.0), nhand=(14.0, 52.0), ndy=-0.90)), (57, _rest), (123, {**_rest, **_up}), (141, _neutral_head), (150, {})]

_pile = dict(nel=(-1.0, 22.0), nhand=(9.0, 8.0), ndy=-0.92, pitch=-8.0, yaw=34.0, eyes=1)
_back = dict(nel=(-8.0, 28.0), nhand=(2.0, 40.0), ndy=-0.92, yaw=34.0, pitch=0.0)
_cast = dict(nel=(6.0, 36.0), nhand=(24.0, 40.0), ndy=-0.90)
_held = lambda x, y, dy, a: dict(stick=(x, y, dy, a, 1))
_gone = dict(stick=(76.0, 16.0, 0.5, 200.0, 0))
FEED = [(0, {}), (15, _pile), (18, {**_pile, **_held(10.0, 7.0, -0.99, 10.0)}), (33, {**_back, **_held(3.0, 40.0, -0.99, 70.0)}),
        (39, {**_cast, **_held(26.0, 42.0, -0.96, 20.0)}), (45, {**_cast, **_held(49.0, 49.0, -0.30, 110.0)}),
        (51, {**_held(68.0, 30.0, 0.30, 200.0)}), (54, _gone), (66, {**_cast, **_gone}), (84, {**_rest, **_neutral_head, **_gone}), (90, {})]

_mugdown = (-25.0, 5.0, -0.98)
_farrest = dict(fel=(4.0, 27.0), fhand=(17.0, 30.0), fdy=-0.95)     # the free hand in front of the knees, so its arm shows
_down = dict(nel=(-12.0, 24.0), nhand=(-20.0, 8.0), ndy=-0.90, **_farrest, mug=_mugdown, pitch=-8.0, eyes=1)
_neck = dict(nel=(-22.0, 30.0), nhand=(-36.0, 40.0), ndy=-0.45, **_farrest, yaw=84.0, pitch=-4.0, eyes=1, mug=_mugdown)
_lift = dict(lute=(290.0, 4.0, -0.75, 54.0), nel=(-12.0, 21.0), nhand=(-8.0, 26.0), ndy=-0.90, **_farrest, mug=_mugdown)
_over = dict(lute=(268.0, 11.0, -0.95, 58.0), nel=(-13.0, 24.0), nhand=(-6.0, 34.0), ndy=-1.10, fel=(8.0, 26.0), fhand=(20.0, 34.0), fdy=-0.95, yaw=60.0,
             mug=_mugdown)
_lap = dict(lute=(249.0, 15.0, -0.95, 62.0), fel=(13.0, 17.0), fhand=(27.0, 27.0), fdy=-1.12, nel=(-9.0, 26.0), ndy=-1.22, yaw=46.0, pitch=-9.0, eyes=0,
            mug=_mugdown)
_strum_hi, _strum_lo = {**_lap, "nhand": (6.0, 24.0)}, {**_lap, "nhand": (9.0, 17.0)}
STRUM = [(0, {}), (15, _down), (21, _down), (33, _neck), (45, _lift), (57, _over), (72, _strum_hi), (81, _strum_hi), (87, _strum_lo), (99, _strum_lo),
         (105, _strum_hi), (117, _strum_hi), (123, _strum_lo), (138, _strum_lo), (144, _strum_hi), (156, _strum_hi), (171, _over), (183, _lift),
         (195, _neck), (207, _down), (213, _down), (228, {**_rest, **_neutral_head}), (240, {})]

EAR = [(0, {}), (3, dict(ear=1.0)), (9, dict(ear=0.0)), (15, dict(ear=0.0)), (18, dict(ear=1.0)), (24, dict(ear=0.0)), (45, {})]
WAKE = [(0, {}), (15, dict(eyes=1)), (27, dict(eyes=2, lift=0.15)), (45, dict(eyes=2, lift=1.0)), (57, dict(eyes=1, lift=1.0, yawn=0.2)),
        (69, dict(eyes=0, lift=1.15, yawn=1.0, ear=1.0)), (87, dict(eyes=0, lift=1.15, yawn=1.0, ear=1.0)), (99, dict(eyes=1, lift=1.0, ear=0.0)),
        (126, dict(eyes=2, lift=1.0)), (144, dict(eyes=1, lift=0.6)), (165, dict(eyes=0, lift=0.0)), (180, {})]

# kind: (whose it is, length in frames, keys)
ACTIONS = {"look": ("who", 150, LOOK), "strum": ("who", 240, STRUM), "feed": ("who", 90, FEED), "ear": ("fox", 45, EAR), "wake": ("fox", 180, WAKE)}
SPARKS_AT = 51                              # frame of "feed" at which the stick reaches the fire


def _mix(a, b, f):
    if isinstance(a, tuple):
        return tuple(_mix(x, y, f) for x, y in zip(a, b))
    return a + (b - a) * f


def pose(kind: str, k: int) -> dict:
    """The pose at frame k of an action."""
    who, length, keys = ACTIONS[kind]
    base = WHO if who == "who" else FOX
    k = max(0, min(k - k % STEP, length))
    i = max(j for j, key in enumerate(keys) if key[0] <= k)
    f0, c0 = keys[i]
    f1, c1 = keys[min(i + 1, len(keys) - 1)]
    a, b = {**base, **c0}, {**base, **c1}
    f = 0.0 if f1 == f0 else (k - f0) / (f1 - f0)
    f = f * f * (3 - 2 * f) if kind != "feed" else f          # ease, except the thrown stick
    out = {}
    for key in base:
        if key in STEPPED:
            out[key] = a[key]
        elif key == "stick":                                   # shown or not comes from the last key; the rest moves
            out[key] = _mix(a[key][:4], b[key][:4], f) + (a[key][4],)
        else:
            out[key] = _mix(a[key], b[key], f)
    return out


def idle(who: str, n: int) -> dict:
    base, every = (WHO, WHO_BREATH) if who == "who" else (FOX, FOX_BREATH)
    return {**base, "breath": int((n % every) / every * BREATHS)}


def _round(v):
    if isinstance(v, tuple):
        return tuple(_round(x) for x in v)
    return round(float(v), 1)


def name(who: str, p: dict) -> str:
    """The file a pose is rendered to: the same numbers give the same name."""
    text = "|".join(f"{k}={_round(p[k])}" for k in sorted(p) if not (k == "stick" and not p[k][4]))
    h = 14695981039346656037
    for c in text.encode():
        h = ((h ^ c) * 1099511628211) % (1 << 64)
    return f"{who}-{h:016x}"


def every_pose() -> dict:
    """{file name: (whose, pose)} of everything the loop and its actions show."""
    out = {}
    for who in ("who", "fox"):
        for b in range(BREATHS):
            p = {**(WHO if who == "who" else FOX), "breath": b}
            out[name(who, p)] = (who, p)
    for kind, (who, length, _) in ACTIONS.items():
        for k in range(0, length, STEP):
            p = pose(kind, k)
            out[name(who, p)] = (who, p)
    return out
