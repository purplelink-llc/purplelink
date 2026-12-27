"""Three 30 s ambience samples for the desert camp: the same campfire in each, a different night around it. Recordings only (recbed).

    HEARTHSIDE_RECORDINGS=DIR python3.12 desert_samples.py --out DIR
"""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

import numpy as np

import recbed

SECONDS, LUFS = 30, -19.5
FIRE = recbed.Layer("campfire", -21.0, (15.0, 35.0), 3.0)
SAMPLES = {
    "A": (FIRE, recbed.Layer("desert-crickets", -33.0, (20.0, 40.0), 3.0)),
    "B": (FIRE, recbed.Layer("desert-wind", -26.0, (20.0, 45.0), 4.0)),
    "C": (FIRE, recbed.Layer("desert-wind", -27.0, (20.0, 45.0), 4.0), recbed.Layer("night-crickets", -33.0, (20.0, 40.0), 3.0)),
}


def measure(path: Path) -> tuple:
    r = subprocess.run([recbed.FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True)
    return (float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1]), float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r.stderr)[-1]))


def encode(x: np.ndarray, gain_db: float, path: Path) -> None:
    af = f"volume={gain_db}dB,alimiter=limit=0.66:attack=3:release=60:level=false,afade=t=in:d=0.5,afade=t=out:st={SECONDS - 0.5}:d=0.5"
    subprocess.run([recbed.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(recbed.SR), "-ac", "2", "-i", "pipe:0", "-af", af,
                    "-c:a", "aac", "-aac_pns", "0", "-b:a", "192k", str(path)], input=np.ascontiguousarray(x.T, dtype=np.float32).tobytes(), check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    for name, layers in SAMPLES.items():
        x = recbed.Bed(layers, seed=1).block(SECONDS * recbed.SR)
        path = out / f"desert-camp-sound-{name}.m4a"
        gain = LUFS - recbed.loudness([x])
        for _ in range(3):                                  # the limiter takes a little off; put it back
            encode(x, gain, path)
            loud, peak = measure(path)
            if abs(loud - LUFS) < 0.2:
                break
            gain += LUFS - loud
        print(f"{path.name}: {loud} LUFS, true peak {peak} dBTP")


if __name__ == "__main__":
    main()
