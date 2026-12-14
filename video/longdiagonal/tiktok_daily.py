#!/usr/bin/env python3
"""Post The Long Diagonal's daily chess Short to its TikTok account once YouTube has made it public (17:00 New York).

Ben 2026-12-13: the old AITA TikTok is now The Long Diagonal, and its daily Short goes out through the same uploader AITA
used ("it can be run exactly the same just with the new video"). So this only stages the day's Short as a one-clip
queue and runs TikTokPipeline's tiktok_upload.py against that queue and the account's own browser profile:

    /usr/local/bin/python3 video/longdiagonal/tiktok_daily.py [YYYY-MM-DD] [--dry-run]

Run by launchd (com.purplelink.longdiagonal-tiktok) every 30 minutes from 17:35 to 20:35. TikTok's web upload often
saves a draft first and publishes it on a later wake (tiktok_upload.py, "TWO-PHASE"), so later wakes finish the post.

- The Short comes from post_daily.find_short (weekly ledger + render). The YouTube video must be public and on the
  channel; nothing posts before that.
- The mp4 is copied into the queue folder: the uploader deletes what it posted, never the render.
- Posts carry TikTok's "AI-generated content" label (synthetic_media): Amy is an animated host with an ElevenLabs
  voice, and the Meta mirror sends is_ai_generated for the same reason.
- One post per day: ~/.purplelink/longdiagonal/tiktok-ledger.json.
- The browser profile is shared with the AITA post-hiding job; both hold PROFILE_LOCK while they use it.

Exit 0: posted, already posted or waiting. Exit 3: BLOCK or the uploader failed (its own codes are in the log).
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import post_daily as pd  # noqa: E402

HOME = Path.home()
ROOT = Path(os.environ.get("LD_TIKTOK_ROOT") or HOME / ".purplelink" / "longdiagonal" / "tiktok")
LEDGER = HOME / ".purplelink" / "longdiagonal" / "tiktok-ledger.json"
PROFILE = HOME / ".tiktok_pipeline" / "chrome-profile-aita"      # the account renamed to The Long Diagonal on 2026-12-13
PROFILE_LOCK = HOME / ".tiktok_pipeline" / "chrome-profile-aita.lock"
TTP = Path("/Volumes/Extreme SSD/TikTokPipeline")
PY = "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"   # TikTokPipeline's Python (Playwright)
BLOCK = 3
TAIL = ("Pause and find the move before Amy shows it. A new puzzle every day, and an opening every Saturday on "
        "YouTube: @LongDiagonalChess\n\n#chess #chesspuzzle #chesstactics #chesstok")


def log(msg: str) -> None:
    print(f"[longdiagonal-tiktok] {msg}", flush=True)


def caption_for(title: str) -> str:
    head = re.sub(r"\s*#\w+", "", title).strip()
    return f"{head}\n\n{TAIL}"


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
    tmp.replace(path)


def stage(date: str, title: str, mp4: Path, root: Path = ROOT) -> str:
    """Write a one-clip queue for `date` (kept as is when it already holds that clip) and copy the mp4 next to it."""
    out = root / "output"
    out.mkdir(parents=True, exist_ok=True)
    cid = f"ld_{date}"
    q = load(out / "post_queue.json")
    if q.get("date") == date and [c.get("id") for c in q.get("candidates", [])] == [cid]:
        if cid in q.get("posted_ids", []):
            return cid
    else:
        q = {"date": date, "generated": dt.datetime.now().isoformat(timespec="seconds"), "posted": False, "posted_ids": [],
             "candidates": [{"id": cid, "title": re.sub(r"\s*#\w+", "", title).strip(), "description": caption_for(title),
                             "split_screen": f"{cid}_split_screen.mp4", "score": 1, "synthetic_media": True}]}
        save(out / "post_queue.json", q)
    dst = out / f"{cid}_split_screen.mp4"
    if not dst.exists():
        shutil.copyfile(mp4, dst)
    return cid


def run_uploader(dry: bool, root: Path = ROOT, wait_s: int = 1200) -> int:
    """tiktok_upload.py on this queue and profile, holding the shared profile lock (waits up to wait_s for it)."""
    PROFILE_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(PROFILE_LOCK, "w") as fh:
        t0 = time.time()
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() - t0 > wait_s:
                    log("the TikTok profile is busy (another job holds it); trying again next wake")
                    return 0
                time.sleep(15)
        env = {**os.environ, "TIKTOK_PIPELINE_ROOT": str(root), "TIKTOK_PROFILE_DIR": str(PROFILE), "TIKTOK_HEADLESS": "1"}
        r = subprocess.run([PY, str(TTP / "tiktok_upload.py"), *(["--dry-run"] if dry else [])], cwd=str(TTP), env=env)
        return r.returncode


def do_day(date: str, dry: bool, *, find=pd.find_short, yt=pd.youtube_item, upload=run_uploader,
           root: Path = ROOT, ledger: Path = LEDGER) -> int:
    led = load(ledger)
    if (led.get(date) or {}).get("posted"):
        log(f"{date}: already posted ({led[date]['posted']})")
        return 0
    if not TTP.exists():
        log(f"{date}: TikTokPipeline folder missing (SSD not mounted?); waiting")
        return 0
    vid, mp4 = find(date)
    if not vid or not mp4 or not mp4.exists():
        log(f"{date}: no daily Short found (id {vid}, file {mp4}); nothing to post")
        return 0
    item = yt(vid)
    if not item or (item.get("snippet") or {}).get("channelId") != pd.CHANNEL:
        log(f"{date}: BLOCK: YouTube {vid} is not on The Long Diagonal")
        return BLOCK
    if (item.get("status") or {}).get("privacyStatus") != "public":
        log(f"{date}: YouTube {vid} is not public yet; TikTok waits for it")
        return 0
    cid = stage(date, item["snippet"]["title"], mp4, root)
    rc = upload(dry, root)
    q = load(root / "output" / "post_queue.json")
    if not dry and cid in q.get("posted_ids", []):
        led[date] = {"posted": dt.datetime.now().isoformat(timespec="seconds"), "youtube": vid}
        save(ledger, led)
        log(f"{date}: posted to TikTok (YouTube {vid})")
        return 0
    if dry:
        log(f"{date}: dry run, uploader exit {rc}")
        return 0 if rc in (0, 1) else BLOCK
    # 0 with the clip still pending means it was saved as a draft; a later wake publishes it
    log(f"{date}: not posted yet (uploader exit {rc}); next wake continues")
    return 0 if rc in (0, 1) else BLOCK


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    days = [a for a in argv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)]
    date = days[0] if days else dt.date.today().isoformat()   # the uploader requires the queue to be dated today
    if date != dt.date.today().isoformat() and not dry:
        log(f"{date}: only today's Short can be posted (the uploader refuses an older queue)")
        return 0
    return do_day(date, dry)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
