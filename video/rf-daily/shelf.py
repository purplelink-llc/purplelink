#!/usr/bin/env python3
"""The dev log shelf: finished episodes made by make_devlog.py, posted in the daily slot on dev log days.

    shelf.py take --day YYYY-MM-DD --out DAYDIR   copy the next episode into the day folder (exit 10: none today)
    shelf.py ready EPISODE                        mark an episode that was watched and approved
    shelf.py list

An episode is used once. It counts as used when the ledger shows a post on a day whose folder holds it.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("RF_DAILY_STATE", Path.home() / ".purplelink" / "rubblefront-daily"))
DEVLOG_DAYS = {2, 6}     # Tuesday and Saturday (ISO weekday); every other day stays a battle clip
NONE_TODAY = 10


def episodes() -> list[str]:
    return [e["id"] for e in json.loads((HERE / "devlogs.json").read_text())["episodes"]]


def used(state: Path, except_day: str = "") -> set[str]:
    """Episodes already posted on another day."""
    days = set()
    ledger = state / "ledger.jsonl"
    for line in ledger.read_text().splitlines() if ledger.exists() else []:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("status") == "posted" and r.get("date") != except_day:
            days.add(r.get("date"))
    out = set()
    for day in days:
        try:
            out.add(json.loads((state / str(day) / "meta.json").read_text()).get("episode"))
        except (OSError, ValueError):
            pass
    return out - {None}


def waiting(state: Path, except_day: str = "") -> list[str]:
    gone = used(state, except_day)
    return [e for e in episodes() if e not in gone and (state / "devlog" / e / "READY").exists()
            and (state / "devlog" / e / "clip.mp4").exists()]


def take(state: Path, day: str, out: Path) -> int:
    if datetime.date.fromisoformat(day).isoweekday() not in DEVLOG_DAYS:
        return NONE_TODAY
    queue = waiting(state, day)
    if not queue:
        print("devlog: the shelf is empty; making a battle clip instead")
        return NONE_TODAY
    out.mkdir(parents=True, exist_ok=True)
    for name in ("clip.mp4", "meta.json", "qa.png"):
        shutil.copy2(state / "devlog" / queue[0] / name, out / name)
    print(f"devlog: {queue[0]} ({len(queue) - 1} left on the shelf)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("take")
    t.add_argument("--day", required=True)
    t.add_argument("--out", required=True, type=Path)
    r = sub.add_parser("ready")
    r.add_argument("episode", choices=episodes())
    sub.add_parser("list")
    a = ap.parse_args()
    if a.cmd == "take":
        return take(STATE, a.day, a.out)
    if a.cmd == "ready":
        if not (STATE / "devlog" / a.episode / "clip.mp4").exists():
            sys.exit(f"{a.episode} has no clip yet")
        (STATE / "devlog" / a.episode / "READY").touch()
    print("ready to post:", ", ".join(waiting(STATE)) or "none")
    print("posted:", ", ".join(sorted(used(STATE))) or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
