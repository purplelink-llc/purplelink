#!/usr/bin/env python3
"""Post one RubbleFront daily clip to TikTok, YouTube Shorts, Instagram Reels and the Facebook Page.

Standing approval (2026-11-28): one clip per day, AI label on. TikTok and YouTube first; Instagram and
Facebook added the same day (Ben: "Yes, both auto-post"). Replies, comments, DMs and spend stay manual.
This wrapper fails closed:

- ~/.purplelink/rubblefront-daily/PAUSE exists          -> post nothing
- the ledger already has a post for today                -> post nothing
- meta.json gates (loudness, length, lint) not all true   -> post nothing
- no ElevenLabs voice from the pinned "rubblefront" voice id, and no VOICE_WAIVED -> post nothing (approval is for the
  cloned-voice version; a text-only day needs Ben's yes)
- SKIP_TIKTOK in the state folder skips TikTok (YouTube still posts)
- TikTok profile must be exactly ~/.tiktok_pipeline/chrome-profile-rubblefront (the uploader's
  default profile is the NL account)
- YouTube channel 'rubblefront' must be confirmed in scripts/yt-channels.json (Ben's step)
- Instagram and Facebook need meta-page.json from meta_install.py, and the live Page name and
  Instagram username must match the pins (post_meta.py)

    python3 post_daily.py DAYDIR [--dry-run] [--only tiktok|youtube|instagram|facebook]
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".purplelink" / "rubblefront-daily"
LEDGER = STATE / "ledger.jsonl"
PAUSE = STATE / "PAUSE"
SKIP_TIKTOK = STATE / "SKIP_TIKTOK"     # Ben 2026-11-28: no TikTok login for now; YouTube only
TT_PROFILE = HOME / ".tiktok_pipeline" / "chrome-profile-rubblefront"
TT_REPO = Path("/Volumes/Extreme SSD/TikTokPipeline")
TT_ROOT = STATE / "tiktok-root"            # this pipeline's own post_queue.json lives here
REPO = Path(__file__).resolve().parents[2]
YT_UPLOAD = REPO / "scripts" / "yt-api-upload.py"
YT_CHANNELS = REPO / "scripts" / "yt-channels.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rf_voice import voice_pin  # noqa: E402
from post_meta import post_facebook, post_instagram  # noqa: E402
from rf_lint import lint  # noqa: E402


def log(msg: str) -> None:
    print(f"[rf-daily] {msg}", flush=True)


def posted_today(platform: str, today: str) -> bool:
    if not LEDGER.exists():
        return False
    for line in LEDGER.read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("date") == today and r.get("platform") == platform and r.get("status") == "posted":
            return True
    return False


def record(platform: str, today: str, status: str, **kw) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a") as f:
        f.write(json.dumps({"date": today, "platform": platform, "status": status,
                            "at": datetime.datetime.now().isoformat(timespec="seconds"), **kw}) + "\n")


def yt_confirmed() -> bool:
    try:
        ch = json.loads(YT_CHANNELS.read_text())
    except (OSError, ValueError):
        return False
    entry = (ch.get("channels") or ch).get("rubblefront") if isinstance(ch, dict) else None
    return bool(entry and entry.get("confirmed") is True)


def post_tiktok(day: Path, meta: dict, dry: bool) -> int:
    if TT_PROFILE.resolve() == (HOME / ".tiktok_pipeline" / "chrome-profile").resolve():
        log("BLOCK: TikTok profile resolves to the NL account")
        return 2
    if not TT_PROFILE.exists():
        log(f"BLOCK: no RubbleFront TikTok login ({TT_PROFILE}); run tiktok_login.py with that profile")
        return 2
    out = TT_ROOT / "output"
    out.mkdir(parents=True, exist_ok=True)
    clip_id = f"rf_{day.name}"
    shutil.copy2(day / "clip.mp4", out / f"{clip_id}.mp4")
    q = {"date": datetime.date.today().isoformat(), "posted_ids": [], "candidates": [{
        "id": clip_id, "score": 1, "split_screen": f"{clip_id}.mp4",
        "title": meta["post"]["yt_title"], "description": meta["post"]["tiktok"],
        "synthetic_media": True}]}
    (out / "post_queue.json").write_text(json.dumps(q, indent=2))
    env = {**os.environ, "TIKTOK_PIPELINE_ROOT": str(TT_ROOT), "TIKTOK_PROFILE_DIR": str(TT_PROFILE),
           "POST_ONLY_IDS": clip_id}
    cmd = [sys.executable, str(TT_REPO / "tiktok_upload.py")] + (["--dry-run"] if dry else [])
    return subprocess.run(cmd, env=env, cwd=TT_REPO).returncode


def recent_titles(day: Path, days: int = 2) -> set[str]:
    """YouTube titles of the clips in the day folders just before this one (by folder date)."""
    try:
        d0 = datetime.date.fromisoformat(day.name)
    except ValueError:
        return set()
    out = set()
    for i in range(1, days + 1):
        f = day.parent / (d0 - datetime.timedelta(days=i)).isoformat() / "meta.json"
        try:
            out.add(json.loads(f.read_text())["post"]["yt_title"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return out


def youtube_title(day: Path, meta: dict) -> str | None:
    """Today's title, never one a recent day used: yt_guard treats an equal title within 24 h as a retry and returns
    the old video, so yesterday's clip would be reported as today's post (2026-12-08, 2026-12-17)."""
    used = recent_titles(day)
    title = meta["post"]["yt_title"]
    if title not in used:
        return title
    caps = meta.get("captions") or []
    hook = meta.get("hook") or [""]
    if caps:
        alt = f"{hook[0]} {caps[0]} | RubbleFront turn-based tactics"
        if alt not in used and len(alt) <= 100 and not lint(alt):
            return alt
    return None


def post_youtube(day: Path, meta: dict, dry: bool) -> int:
    if not yt_confirmed():
        log("BLOCK: no confirmed 'rubblefront' entry in scripts/yt-channels.json (Ben adds it; see the rubblefront-daily-content skill)")
        return 2
    title = youtube_title(day, meta)
    if title is None:
        log(f"BLOCK: title {meta['post']['yt_title']!r} was used by a recent day and no other title fits; "
            "uploading it would return the old video instead")
        return 5
    if title != meta["post"]["yt_title"]:
        log(f"youtube: title {meta['post']['yt_title']!r} was used by a recent day; using {title!r}")
    cmd = [sys.executable, str(YT_UPLOAD), "--channel", "rubblefront", "--kind", "gameplay-short",
           str(day / "clip.mp4"), "--title", title,
           "--description", meta["post"]["yt_description"], "--synthetic", "--privacy", "public"]
    if dry:
        cmd.append("--dry-run")
    return subprocess.run(cmd).returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("day", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", choices=["tiktok", "youtube", "instagram", "facebook"])
    a = ap.parse_args()
    today = datetime.date.today().isoformat()

    if PAUSE.exists():
        log(f"paused ({PAUSE}); nothing posted")
        return 1
    meta = json.loads((a.day / "meta.json").read_text())
    g = meta.get("gates", {})
    if not (g.get("lufs_ok") and g.get("peak_ok") and g.get("len_ok")):
        log(f"BLOCK: clip gates failed {g}")
        return 3
    bad = [e for t in meta["post"].values() for e in lint(t)]
    if bad:
        log(f"BLOCK: wording lint {bad}")
        return 3
    if not meta.get("synthetic_media"):
        log("BLOCK: synthetic_media must be true (AI art, cloned voice)")
        return 3
    v = meta.get("voice") or {}
    pin = voice_pin()
    voiced = bool(v.get("engine") == "elevenlabs" and pin and v.get("voice_id") == pin and v.get("lines"))
    if voiced and "voice" not in meta.get("ai_line", ""):
        log("BLOCK: voiced clip without the art-and-voice disclosure line")
        return 3
    if not voiced and not (a.day / "VOICE_WAIVED").exists():
        log("BLOCK: no voice-over from the pinned RubbleFront voice; the standing approval covers "
            "the cloned-voice version only")
        if not a.dry_run:
            return 3

    rc = 0
    for plat, fn in (("tiktok", post_tiktok), ("youtube", post_youtube),
                     ("instagram", post_instagram), ("facebook", post_facebook)):
        if a.only and a.only != plat:
            continue
        if plat == "tiktok" and SKIP_TIKTOK.exists():
            log(f"tiktok: skipped ({SKIP_TIKTOK})")
            continue
        if posted_today(plat, today):
            log(f"{plat}: already posted today; skipping")
            continue
        r = fn(a.day, meta, a.dry_run)
        if not a.dry_run:
            record(plat, today, "posted" if r == 0 else f"failed:{r}", clip=str(a.day))
        log(f"{plat}: exit {r}{' (dry run)' if a.dry_run else ''}")
        rc = rc or r
    return rc


if __name__ == "__main__":
    sys.exit(main())
