#!/usr/bin/env python3
"""Pick today's RubbleFront daily design: which battle to capture and how to frame it.

    python3 pick_design.py --day YYYY-MM-DD --days N --seed S --out DIR/design.json [--state DIR]

Three days in four use a generated battle (trailer scene x<N>, built from a seeded plan: biome,
weather, shape, units, cover). The game's dice are deterministic per seed, so cover_probe.gd
resolves every candidate first and only a variant whose steps all run and land at least one hit
is chosen. Since 2026-12-25 the pick leads with cover breaking: first a miss that still brings the
wall down, then any shot that does (see story()). Within that it avoids yesterday's biome and
shape (ledger: STATE/designs.json). The fourth day uses a hand-staged scene. Format, hook pick and music bed rotate by day.

Positions are staged; every hit chance and result is the game's own roll.
Prints the design JSON; exits 0 even when the probe fails (then mode is "staged").
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

GODOT = "/Applications/Godot.app/Contents/MacOS/Godot"
MUSIC = Path("/Volumes/Extreme SSD/RubbleFront/game/audio/music")
# Aimed-shot scenes only: b (overwatch) and e (artillery strike) log no aimed shot, so make_clip
# finds no landed shot in them and the gate refuses the day.
STAGED = ["a", "c", "d", "f", "g1", "g3"]
FORMATS = ["strip", "bigodds", "tall", "tally"]
WINDOW = 40          # generated variants probed per day; day N probes N*40+1 .. N*40+40 (never reused)
LEVELS = ["mid", "high"]
SEED_STEPS = 8       # dice seeds tried per day (SEED, SEED+1000, ...): one seed deals every variant the same few rolls
PROBE = Path(__file__).resolve().parent / "cover_probe.gd"


def probe(worktree: Path, seeds: list[int], vfrom: int, vto: int) -> list[dict]:
    cmd = [GODOT, "--headless", "--path", str(worktree / "game"), "-s", str(PROBE),
           "--", "--seeds=" + ",".join(map(str, seeds)), f"--vfrom={vfrom}", f"--vto={vto}"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return []
    out = []
    for line in p.stdout.splitlines():
        if line.startswith("GEN "):
            try:
                out.append(json.loads(line[4:]))
            except json.JSONDecodeError:
                pass
    return out


def story(c: dict) -> int:
    """How well a resolved battle shows cover breaking. 3: a miss brings the wall down and a later shot
    at the same enemy lands. 2: a miss brings it down. 1: a hit does. 0: every wall stands."""
    best = 0
    for i, s in enumerate(c["shots"]):
        if s.get("broke") and not s["hit"]:
            best = max(best, 3 if any(n["hit"] and n["foe"] == s["foe"] for n in c["shots"][i + 1:]) else 2)
        elif s.get("broke"):
            best = max(best, 1)
    return best


def choose(cands: list[dict], prev: dict) -> dict | None:
    """The best story wins; among equals, one that differs from yesterday's biome and shape."""
    ok = [c for c in cands if c.get("ok")]
    if not ok:
        return None
    return max(ok, key=lambda c: (story(c), c["plan"]["biome"] != prev.get("biome"),
                                  c["plan"]["shape"] != prev.get("shape")))


def bed_for(family: str, days: int) -> str:
    lvl = LEVELS[(days // 2) % len(LEVELS)]
    for name in (f"battle_{family}{lvl}_drive", f"battle_{family}{lvl}"):
        if (MUSIC / f"{name}.ogg").exists():
            return str(MUSIC / f"{name}.ogg")
    return str(MUSIC / "battle_mid_drive.ogg")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--days", required=True, type=int)
    ap.add_argument("--seed", required=True, type=int)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--state", type=Path, default=Path.home() / ".purplelink" / "rubblefront-daily")
    ap.add_argument("--worktree", type=Path, default=Path(os.environ.get(
        "RF_WORKTREE", "/Volumes/Extreme SSD/_worktrees/RubbleFront/daily-capture")))
    a = ap.parse_args()
    d = a.days
    ledger_path = a.state / "designs.json"
    try:
        ledger = json.loads(ledger_path.read_text())
    except (OSError, json.JSONDecodeError):
        ledger = {}
    prev = ledger.get((date.fromisoformat(a.day) - timedelta(days=1)).isoformat(), {})

    design = {"day": a.day, "seed": a.seed, "format": FORMATS[(d + d // 4) % len(FORMATS)],
              "pick": d, "mode": "staged"}
    if d % 4 != 3:
        cands = probe(a.worktree, [a.seed + 1000 * k for k in range(SEED_STEPS)],
                      d * WINDOW + 1, d * WINDOW + WINDOW)
        pick = choose(cands, prev)
        design["probed"] = {"window": [d * WINDOW + 1, d * WINDOW + WINDOW], "n": len(cands),
                            "ok": sum(bool(c.get("ok")) for c in cands)}
        if pick:
            P = pick["plan"]
            design.update(mode="gen", seed=pick["seed"], story=story(pick), scene=f"x{pick['v']}", biome=P["biome"], weather=P["weather"],
                          shape=P["shape"], west=P["west"], shots=pick["shots"],
                          accent=P["biome"],
                          bed=bed_for({"snow": "snow_", "desert": "desert_"}.get(P["biome"], ""), d))
    if design["mode"] == "staged":
        design.update(scene=STAGED[(d // 4) % len(STAGED)], accent="ruins", biome=None, shape=None,
                      bed=bed_for("", d))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(design, indent=2))
    ledger[a.day] = {k: design.get(k) for k in ("mode", "scene", "biome", "shape", "format")}
    a.state.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(json.dumps(dict(sorted(ledger.items())[-60:]), indent=2))
    print(json.dumps(design))
    return 0


if __name__ == "__main__":
    sys.exit(main())
