#!/usr/bin/env python3
"""Post The Long Diagonal's daily chess Short to its TikTok account once YouTube has made it public (17:00 New York).

Ben 2026-12-13: the old AITA TikTok is now The Long Diagonal, and its daily Short goes out through the same uploader AITA
used ("it can be run exactly the same just with the new video"). So this only stages the day's Short as a one-clip
queue and runs TikTokPipeline's tiktok_upload.py against that queue and the account's own browser profile:

    /usr/local/bin/python3 video/longdiagonal/tiktok_daily.py [YYYY-MM-DD] [--dry-run]
    /usr/local/bin/python3 video/longdiagonal/tiktok_daily.py --clips [--dry-run]

--clips posts the opening clips (ledger keys clip-epNN-<kind>) instead: the oldest clip that is public on YouTube and not
on TikTok yet, one per run. Clips go public at 12:00 New York, so com.purplelink.longdiagonal-tiktok-clips wakes from
12:35 to 15:35 and never meets the daily Short's 17:35 to 20:35 window (Ben 2026-12-13: "post the trap clips too").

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
CLIP_TAIL = ("From this week's opening video on The Long Diagonal. The full lesson is on YouTube: @LongDiagonalChess\n\n"
             "#chess #chessopenings #chesstips #chesstok")
FIRST_CLIP = "2026-12-09"      # clips that went public before the TikTok account was The Long Diagonal are never posted
TAIL = ("Pause and find the move before Amy, our animated host, plays it at the end. A new puzzle every day, and an opening every Saturday on "
        "YouTube: @LongDiagonalChess\n\n#chess #chesspuzzle #chesstactics #chesstok")


def log(msg: str) -> None:
    print(f"[longdiagonal-tiktok] {msg}", flush=True)


def caption_for(title: str, tail: str = TAIL) -> str:
    head = re.sub(r"\s*#\w+", "", title).strip()
    return f"{head}\n\n{tail}"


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


def stage(date: str, title: str, mp4: Path, root: Path = ROOT, cid: str | None = None, tail: str = TAIL) -> str:
    """Write a one-clip queue dated `date` (kept as is when it already holds that clip) and copy the mp4 next to it."""
    out = root / "output"
    out.mkdir(parents=True, exist_ok=True)
    cid = cid or f"ld_{date}"
    q = load(out / "post_queue.json")
    if q.get("date") == date and [c.get("id") for c in q.get("candidates", [])] == [cid]:
        if cid in q.get("posted_ids", []):
            return cid
    else:
        q = {"date": date, "generated": dt.datetime.now().isoformat(timespec="seconds"), "posted": False, "posted_ids": [],
             "candidates": [{"id": cid, "title": re.sub(r"\s*#\w+", "", title).strip(), "description": caption_for(title, tail),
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


def clip_jobs(today: str, root: Path = pd.CHESS) -> list[tuple[str, str, Path]]:
    """(ledger key, YouTube id, mp4) of the opening clips due by `today` (publishAt, UTC date), oldest first."""
    led = load(root / "weekly" / "ledger.json")
    jobs = []
    for key, e in led.items():
        m = re.fullmatch(r"clip-(ep\d+)-(\w+)", key)
        when = ((e or {}).get("publishAt") or "")[:10]
        if m and e.get("video") and FIRST_CLIP <= when <= today:
            jobs.append((when, key, e["video"], root / "episodes" / m[1] / "clips" / m[2] / "out" / "L2dLongTall.mp4"))
    return [j[1:] for j in sorted(jobs)]


def do_clip(today: str, dry: bool, *, jobs=None, yt=pd.youtube_item, upload=run_uploader,
            root: Path = ROOT, ledger: Path = LEDGER) -> int:
    """Post the oldest due clip that is public and not on TikTok yet (one per run)."""
    led = load(ledger)
    if not TTP.exists():
        log("clips: TikTokPipeline folder missing (SSD not mounted?); waiting")
        return 0
    for key, vid, mp4 in (clip_jobs(today) if jobs is None else jobs):
        if (led.get(key) or {}).get("posted"):
            continue
        if not mp4.exists():
            log(f"{key}: render missing ({mp4}); skipped")
            continue
        item = yt(vid)
        if not item or (item.get("snippet") or {}).get("channelId") != pd.CHANNEL:
            log(f"{key}: BLOCK: YouTube {vid} is not on The Long Diagonal")
            return BLOCK
        if (item.get("status") or {}).get("privacyStatus") != "public":
            log(f"{key}: YouTube {vid} is not public yet; waiting")
            return 0
        cid = f"ld_{key}"
        stage(today, item["snippet"]["title"], mp4, root, cid=cid, tail=CLIP_TAIL)
        rc = upload(dry, root)
        if dry:
            log(f"{key}: dry run, uploader exit {rc}")
            return 0 if rc in (0, 1) else BLOCK
        if cid in load(root / "output" / "post_queue.json").get("posted_ids", []):
            led[key] = {"posted": dt.datetime.now().isoformat(timespec="seconds"), "youtube": vid}
            save(ledger, led)
            log(f"{key}: posted to TikTok (YouTube {vid})")
            return 0
        log(f"{key}: not posted yet (uploader exit {rc}); next wake continues")
        return 0 if rc in (0, 1) else BLOCK
    log("clips: nothing due")
    return 0


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    if "--clips" in argv:
        return do_clip(dt.date.today().isoformat(), dry)
    days = [a for a in argv if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)]
    date = days[0] if days else dt.date.today().isoformat()   # the uploader requires the queue to be dated today
    if date != dt.date.today().isoformat() and not dry:
        log(f"{date}: only today's Short can be posted (the uploader refuses an older queue)")
        return 0
    return do_day(date, dry)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
