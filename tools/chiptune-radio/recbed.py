"""Ambience beds made from real recordings.

A theme names its layers (`recorded`): which recording, how loud (LUFS) and how long its windows are. recordings.json says which file that is,
its sha256, the high-pass and the usable regions. The files themselves live outside the repository, in the folder HEARTHSIDE_RECORDINGS; a
missing or changed file stops the render (nothing is ever synthesised in its place).

Each layer is an endless seeded shuffle of its recording: the usable regions are cut into windows of uneven length, the windows are played in a
shuffled order with equal-power crossfades, and only when all of them have been heard are the regions cut again, differently. So a layer does
not return to a stretch of its recording until it has been through the rest of it, and no window starts in the material just played. Layers
are independent, so their combinations do not repeat. A layer marked `lull` is cut where the recording is quietest, so waves cross over between
waves. Each layer has one gain, measured over all its usable material: the recording's own swells and lulls stay.

The schedule depends only on the seed and the position, so a short preview is the start of the long video."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 44100
ENV = "HEARTHSIDE_RECORDINGS"
MANIFEST = Path(__file__).with_name("recordings.json")
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")


class RecordingError(RuntimeError):
    pass


@dataclass(frozen=True)
class Layer:
    recording: str                 # a key in recordings.json
    lufs: float                    # the layer's integrated loudness in the sum
    window: tuple                  # (shortest, longest) window, seconds
    xfade: float = 3.0             # seconds of equal-power crossfade between windows
    lull: bool = False             # cut at quiet moments (waves)
    soften: tuple = ()             # ((second of the recording, dB down), ...): single pops that would be recognised each time they return


def entry(key: str) -> dict:
    recs = json.loads(MANIFEST.read_text())["recordings"]
    if key not in recs:
        raise RecordingError(f"{MANIFEST.name} has no recording {key!r}")
    return recs[key]


def locate(key: str) -> Path:
    """The recording's file, after checking that it is there and is the file the manifest names."""
    e = entry(key)
    folder = os.environ.get(ENV)
    if not folder:
        raise RecordingError(f"set {ENV} to the folder that holds the recordings named in {MANIFEST.name}")
    path = Path(folder) / e["file"]
    if not path.is_file():
        raise RecordingError(f"recording {key!r}: {e['file']} is not in the {ENV} folder")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != e["sha256"]:
        raise RecordingError(f"recording {key!r}: {e['file']} does not match the sha256 in {MANIFEST.name}")
    return path


def decode(path: Path, highpass: float) -> np.ndarray:
    """The recording as float32 (2, n) at SR. Float all the way, so a peak above full scale survives to the limiter."""
    cmd = [FFMPEG, "-v", "error", "-i", str(path), "-af", f"highpass=f={highpass}:poles=2,aresample={SR}", "-ac", "2", "-ar", str(SR),
           "-f", "f32le", "-c:a", "pcm_f32le", "pipe:1"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode:
        raise RecordingError(f"could not read {path.name}: {r.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).T.copy()


def loudness(blocks) -> float:
    """Integrated loudness (LUFS) of an iterable of float32 (2, n) blocks at SR, by ffmpeg's ebur128."""
    p = subprocess.Popen([FFMPEG, "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0",
                          "-af", "ebur128=framelog=quiet", "-f", "null", "-"], stdin=subprocess.PIPE, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL)
    for x in blocks:
        p.stdin.write(np.ascontiguousarray(x.T, dtype=np.float32).tobytes())
    p.stdin.close()
    err = p.stderr.read().decode(errors="replace")
    p.wait()
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    if not m:
        raise RecordingError("could not measure loudness:\n" + err[-500:])
    return float(m[-1])


def dip(x: np.ndarray, rate: int, t: float, cut_db: float, hold: float, ramp: float) -> None:
    """Turns x (2, n) down by cut_db around second t, in place: all of it within `hold` seconds of t, raised-cosine ramps of `ramp` seconds."""
    i0, i1 = max(0, int((t - hold - ramp) * rate)), min(x.shape[1], int((t + hold + ramp) * rate) + 1)
    if i1 <= i0:
        return
    d = np.clip((hold + ramp - np.abs(np.arange(i0, i1) / rate - t)) / ramp, 0.0, 1.0)
    g = 1.0 + (10 ** (-cut_db / 20) - 1.0) * (0.5 - 0.5 * np.cos(np.pi * d))
    x[:, i0:i1] = x[:, i0:i1] * g


class Track:
    """One layer: the endless shuffle of one recording."""

    def __init__(self, audio: np.ndarray, regions: list, layer: Layer, seed, gain: float):
        self.audio, self.layer, self.gain = audio, layer, float(gain)
        self.x = int(round(layer.xfade * SR))
        lo, hi = (int(round(v * SR)) for v in layer.window)
        self.lo, self.hi = lo, hi
        self.regions = [(int(round(a * SR)), min(int(round(b * SR)), audio.shape[1])) for a, b in regions]
        short = [(a, b) for a, b in self.regions if b - a < lo + self.x]
        if short:
            raise RecordingError(f"recording {layer.recording!r}: a usable region is shorter than one window")
        self.env = None
        if layer.lull:
            h = SR // 10                                             # loudness over about a second, every tenth of a second
            p = np.add.reduceat((audio.astype(np.float64) ** 2).sum(0), np.arange(0, audio.shape[1], h))
            self.env = np.convolve(p, np.ones(10) / 10, mode="same")
        self.rng = np.random.default_rng(seed)
        self.plan: list = []                                         # (output start, source start, length, round)
        self.end, self.round = 0, 0

    def _cut(self) -> list:
        """One round: every region cut into windows [a, b) that overlap their neighbours by the crossfade."""
        out = []
        for a, b in self.regions:
            at = a
            while b - at >= self.lo + self.x:
                left = b - at
                if left <= self.hi:
                    out.append((at, b))
                    break
                want = at + int(self.rng.integers(self.lo, self.hi + 1))
                want = min(want, b - self.lo)                        # never leave a stub too short to be a window
                if self.env is not None:
                    h = SR // 10
                    i0, i1 = max(at + self.lo, want - 6 * SR) // h, min(b - self.lo, want + 6 * SR) // h
                    if i1 > i0:
                        want = (i0 + int(np.argmin(self.env[i0:i1]))) * h
                out.append((at, min(want + self.x, b)))
                at = want
        return out

    def _extend(self, upto: int) -> None:
        while self.end < upto + self.x:
            windows = self._cut()
            last = (self.plan[-1][1], self.plan[-1][1] + self.plan[-1][2]) if self.plan else None
            for a, b in self._order([windows[i] for i in self.rng.permutation(len(windows))], last):
                start = max(0, self.end - self.x) if self.plan else 0
                self.plan.append((start, a, b - a, self.round))
                self.end = start + (b - a)
            self.round += 1

    @staticmethod
    def _order(shuffled: list, last) -> list:
        """The shuffled windows, reordered so that no window follows one it shares material with (neighbours share a crossfade's length:
        played back to back they would add up in step, louder, and be heard twice)."""
        def apart(p, q):
            return p is None or q is None or p[1] <= q[0] or q[1] <= p[0]
        order: list = []
        rest = list(shuffled)
        while rest:
            prev = order[-1] if order else last
            k = next((i for i, w in enumerate(rest) if apart(prev, w)), None)
            if k is not None:
                order.append(rest.pop(k))
                continue
            w = rest.pop(0)                                          # only neighbours are left: tuck it in somewhere it fits
            at = next((i for i in range(len(order)) if apart(order[i - 1] if i else last, w) and apart(w, order[i])), len(order))
            order.insert(at, w)
        return order

    def block(self, pos: int, n: int) -> np.ndarray:
        self._extend(pos + n)
        out = np.zeros((2, n), np.float32)
        x = self.x
        for k, (start, src, length, _) in enumerate(self.plan):
            a, b = max(pos, start), min(pos + n, start + length)
            if b <= a:
                continue
            i = np.arange(a - start, b - start)
            g = np.full(len(i), self.gain, np.float64)
            if k:
                g[i < x] *= np.sin(0.5 * np.pi * (i[i < x] + 0.5) / x)
            tail = i >= length - x
            g[tail] *= np.cos(0.5 * np.pi * (i[tail] - (length - x) + 0.5) / x)
            out[:, a - pos:b - pos] += self.audio[:, src + (a - start):src + (b - start)] * g.astype(np.float32)
        return out

    def first_repeat(self, horizon: float) -> float | None:
        """Seconds of output before a window plays source material already heard (more than the crossfades), or None within `horizon`."""
        self._extend(int(horizon * SR))
        heard: list = []
        for start, src, length, _ in self.plan:
            if start >= horizon * SR:
                break
            a, b = src + self.x, src + length - self.x
            for c, d in heard:
                if min(b, d) - max(a, c) > SR:
                    return start / SR
            heard.append((a, b))
        return None


class Bed:
    """A theme's recorded layers summed."""

    def __init__(self, layers: tuple, seed: int = 1, drop: tuple = ()):
        self.tracks: list = []
        self.used: list = []
        self.pos = 0
        for i, layer in enumerate(layers):
            if layer.recording in drop:
                continue
            e = entry(layer.recording)
            audio = decode(locate(layer.recording), e.get("highpass", 45))
            usable = (audio[:, int(a * SR):int(b * SR)] for a, b in e["regions"])
            gain = 10 ** ((layer.lufs - loudness(usable)) / 20)
            for t, cut in layer.soften:                              # after the gain: the layer's level stays what it was
                dip(audio, SR, t, cut, 0.03, 0.03)
            self.tracks.append(Track(audio, e["regions"], layer, [seed, 97, i], gain))
            self.used.append({"recording": layer.recording, "file": e["file"], "sha256": e["sha256"], "gain_db": round(20 * float(np.log10(gain)), 2)})

    def block(self, n: int) -> np.ndarray:
        out = np.zeros((2, n), np.float32)
        for t in self.tracks:
            out += t.block(self.pos, n)
        self.pos += n
        return out
