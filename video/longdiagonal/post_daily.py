#!/usr/bin/env python3
"""Mirror The Long Diagonal's daily chess Short to its Facebook Page and Instagram as a Reel, after YouTube has made it
public (17:00 New York). Run daily at 17:20 by launchd (com.purplelink.longdiagonal-meta).

    /usr/local/bin/python3 video/longdiagonal/post_daily.py [YYYY-MM-DD] [--dry-run] [--days N]

With no date it does today and the N-1 days before (default N=2), so one missed run catches up the next day; older
days are never posted (a stale puzzle in the feed is worse than a gap). Per day and platform it posts once: the ledger
~/.purplelink/longdiagonal/meta-ledger.json records each post id.

Where a day's Short comes from:
- the weekly job's ledger (~/.purplelink/chess-host/weekly/ledger.json: date -> YouTube id) and its render
  weekly/weeks/<monday>/<date>-<puzzle>/out/L2dDashTall.mp4;
- before that job, the hand-made week 2026-12-07: episodes/shorts-week-2026-12-07/<date>-<puzzle>/out-v4/short-<date>-v4.mp4,
  YouTube ids from its upload-v4-log.txt.
The YouTube video must be public; its title is the caption's first line. Nothing posts for a day with no file or no id.

Exit 0: everything posted, already posted, or waiting (no Short today, Instagram not linked yet). Exit 2: blocked by setup.
Exit 3: Meta refused or a check failed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meta  # noqa: E402

NY = ZoneInfo("America/New_York")
CHESS = Path.home() / ".purplelink" / "chess-host"
LEDGER = meta.HOME / "meta-ledger.json"
YT_TOKEN = Path.home() / ".config" / "purplelink" / "yt_token_longdiagonal.json"
CHANNEL = "UCZr4C0JFJYMAGZn9LgjKK0A"
TAIL = ("Pause and find the move before Amy, our animated host, plays it at the end. A new puzzle every day on The Long Diagonal.\n\n"
        "#chess #chesspuzzle #chesstactics")


def find_short(date: str, root: Path = CHESS) -> tuple[str | None, Path | None]:
    """(YouTube id, mp4) for the daily Short of `date`, from the weekly job or the hand-made first week."""
    led = root / "weekly" / "ledger.json"
    if led.exists():
        e = json.loads(led.read_text()).get(date)
        if e:
            hits = sorted(glob.glob(str(root / "weekly" / "weeks" / "*" / f"{date}-*" / "out" / "L2dDashTall.mp4")))
            return e.get("video"), Path(hits[-1]) if hits else None
    for wk in sorted(glob.glob(str(root / "episodes" / "shorts-week-*"))):
        mp4s = glob.glob(os.path.join(wk, f"{date}-*", "out-v4", f"short-{date}-v4.mp4"))
        logf = os.path.join(wk, "upload-v4-log.txt")
        if not mp4s or not os.path.exists(logf):
            continue
        vid = None
        cur = None
        for line in open(logf):
            m = re.match(r"== (\d{4}-\d{2}-\d{2})-", line)
            if m:
                cur = m.group(1)
                continue
            m = re.search(r"youtu\.be/([\w-]{11})", line)
            if m and cur == date:
                vid = m.group(1)          # the last successful upload for the day wins
        return vid, Path(mp4s[0])
    return None, None


def youtube_item(video_id: str) -> dict | None:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=Credentials.from_authorized_user_file(str(YT_TOKEN)), cache_discovery=False)
    items = yt.videos().list(part="snippet,status", id=video_id).execute().get("items", [])
    return items[0] if items else None


def caption_for(title: str) -> str:
    head = re.sub(r"\s*#shorts\b", "", title).strip()
    return f"{head}\n\n{TAIL}"


def load_ledger(path: Path = LEDGER) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def save_ledger(led: dict, path: Path = LEDGER) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(led, indent=1, sort_keys=True))
    tmp.replace(path)


def do_day(date: str, c: dict, led: dict, dry: bool, *, find=find_short, yt=youtube_item,
           fb=meta.post_facebook, ig=meta.post_instagram, ident=meta.check_identity) -> int:
    done = led.get(date, {})
    todo = [p for p in ("facebook", "instagram") if p not in done]
    if not todo:
        meta.log(f"{date}: already posted ({', '.join(f'{k} {v}' for k, v in done.items())})")
        return 0
    vid, mp4 = find(date)
    if not vid or not mp4 or not mp4.exists():
        meta.log(f"{date}: no daily Short found (id {vid}, file {mp4}); nothing to post")
        return 0
    item = yt(vid)
    if not item or (item.get("snippet") or {}).get("channelId") != CHANNEL:
        meta.log(f"{date}: BLOCK: YouTube {vid} is not on The Long Diagonal")
        return meta.BLOCK
    if (item.get("status") or {}).get("privacyStatus") != "public":
        meta.log(f"{date}: YouTube {vid} is not public yet; Facebook and Instagram wait for it")
        return 0
    cap = caption_for(item["snippet"]["title"])
    worst = 0
    for plat in todo:
        why = ident(c, plat)
        if why:
            code, reason = why
            meta.log(f"{date}: {plat}: {'waiting' if code == meta.WAIT else 'BLOCK'}: {reason}")
            if code != meta.WAIT:
                worst = max(worst, code)
            continue
        code, out = (fb if plat == "facebook" else ig)(c, mp4, cap, dry)
        if code:
            meta.log(f"{date}: {plat}: FAILED: {out}")
            worst = max(worst, code)
            continue
        meta.log(f"{date}: {plat}: {out if dry else 'posted ' + out} (YouTube {vid})")
        if not dry:
            led.setdefault(date, {})[plat] = out
    return worst


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("date", nargs="?")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--days", type=int, default=2)
    a = ap.parse_args(argv)
    c = meta.load_config()
    if c is None:
        return meta.BLOCK
    if a.date:
        dates = [a.date]
    else:
        today = dt.datetime.now(NY).date()
        dates = [(today - dt.timedelta(days=i)).isoformat() for i in reversed(range(max(1, a.days)))]
    led = load_ledger()
    worst = 0
    for d in dates:
        worst = max(worst, do_day(d, c, led, a.dry_run))
        if not a.dry_run:
            save_ledger(led)
    return worst


if __name__ == "__main__":
    sys.exit(main())
