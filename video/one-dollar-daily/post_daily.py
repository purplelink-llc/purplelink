#!/usr/bin/env python3
"""Post (or dry-run) one One Dollar daily Short on every channel, one independent step per platform.

    python3 post_daily.py EPISODE_DIR [--dry-run] [--only youtube|instagram|facebook|tiktok] [--reconcile]

EPISODE_DIR holds the episode.json and MP4 that video/build-one-dollar.mjs made. Standing approval: Ben, 2026-12-16
("post it across our channels every day"); the on-screen voice label is gone at his request, the platform-level
synthetic-content flags stay on (YouTube containsSyntheticMedia=true, passed here). This wrapper fails closed:

- ~/.purplelink/one-dollar-daily/PAUSE exists            -> post nothing
- the episode is a SIMULATION (fabricated stats)          -> never posts (a dry run may still print it)
- the episode is not in history.json (build ran --dry-run) -> nothing is posted: the history entry is the duplicate guard
- a platform already has status posted or queued today    -> that platform is skipped (retry never re-renders or re-posts)
- a platform with no account or token                     -> skipped and reported "missing", never created or signed in

Platforms reuse the existing paths, nothing new talks to an API:
- youtube    scripts/yt_guard.guarded_upload on the registered "purplelink" channel (the same call scripts/yt-api-upload.py makes,
             without its automatic reel-add, so the Reel can carry the page link and its own tag)
- instagram  backend/scripts/social.py instagram reel-add (inbox, then the standing-approval queue; the engine posts it)
- facebook   the same Reel entry: the engine also queues a Facebook Page Reel from it
- tiktok     TikTokPipeline/tiktok_upload.py with a dedicated Purplelink profile, only when ~/.tiktok_pipeline/chrome-profile-purplelink exists

Instagram and Facebook post later (status queued); `--reconcile` (run_day.sh does it every day) copies the ids and URLs back from the
queue items into history.json.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".purplelink" / "one-dollar-daily"
PAUSE = STATE / "PAUSE"
REPO = Path(__file__).resolve().parents[2]
SOCIAL = REPO / "backend" / "scripts" / "social.py"
HUB = REPO / "scripts" / "hub" / "hub.py"
YT_UPLOAD = REPO / "scripts" / "yt-api-upload.py"
YT_CHANNELS = REPO / "scripts" / "yt-channels.json"
QUEUE = HOME / ".purplelink" / "social" / "queue"
REELS = HOME / ".purplelink" / "social" / "instagram" / "reels"
TT_PROFILE = HOME / ".tiktok_pipeline" / "chrome-profile-purplelink"
TT_NL_PROFILE = HOME / ".tiktok_pipeline" / "chrome-profile"
TT_REPO = Path("/Volumes/Extreme SSD/TikTokPipeline")
PAGE = "https://purplelink.llc/labs/one-dollar/"
ASSET = "one-dollar-short"
KIND = "experiment-short"
PLATFORMS = ["youtube", "instagram", "facebook", "tiktok"]
TAGS = ["One Dollar Experiment", "social experiment", "transparency"]
PY = sys.executable


def log(msg: str) -> None:
    print(f"[one-dollar] {msg}", flush=True)


# ---------------------------------------------------------------- history
def hist_path(ep: dict) -> Path:
    return Path(ep["snapshot"]).parent.parent / "history.json"


def load_hist(p: Path) -> dict:
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {"episodes": []}


def save_hist(p: Path, h: dict) -> None:
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(h, indent=1))
    os.replace(tmp, p)


def entry_of(h: dict, date: str) -> dict | None:
    return next((e for e in h["episodes"] if e["date"] == date), None)


def record(hp: Path, date: str, platform: str, **kw) -> None:
    h = load_hist(hp)
    e = entry_of(h, date)
    e.setdefault("posts", {})[platform] = {**kw, "at": dt.datetime.now().isoformat(timespec="seconds")}
    save_hist(hp, h)


# ---------------------------------------------------------------- links
def hub_utm(platform: str, date: str) -> str:
    """A hub-made tagged link for this platform (one utm_content per platform and day, never reused)."""
    ymd = date.replace("-", "")[2:]
    r = subprocess.run([PY, str(HUB), "utm", PAGE, "--asset", ASSET, "--channel", platform, "--content", f"{ASSET}-{platform}-{ymd}"],
                       capture_output=True, text=True, timeout=120)
    url = (r.stdout.strip().splitlines() or [""])[-1]
    if r.returncode != 0 or not url.startswith("https://purplelink.llc/"):
        raise RuntimeError(f"hub.py utm failed for {platform}: {(r.stderr or r.stdout).strip()[-200:]}")
    return url


def links_for(ep: dict, entry: dict | None, dry: bool, hp: Path | None) -> dict:
    """Reuse the stored link per platform (a retry keeps its tag); make and store a new one only on a real run."""
    stored = dict((entry or {}).get("utm") or {})
    out = {}
    for p in PLATFORMS:
        out[p] = stored.get(p) or hub_utm(p, ep["date"])
    if not dry and entry is not None and out != stored:
        h = load_hist(hp)
        entry_of(h, ep["date"])["utm"] = out
        save_hist(hp, h)
    return out


def fill(text: str, links: dict) -> str:
    return re.sub(r"\{link:(\w+)\}", lambda m: links[m.group(1)], text)


def tag_of(url: str) -> str:
    m = re.search(r"utm_content=([\w.\-]+)", url)
    return m.group(1) if m else ""


# ---------------------------------------------------------------- payloads (identical in dry run and live run)
def payloads(ep: dict, links: dict) -> dict:
    pf = ep["platforms"]
    yt_desc = fill(pf["youtube"]["description"], links)
    yt = {"channel": "purplelink", "kind": KIND, "title": pf["youtube"]["title"], "description": yt_desc, "tags": TAGS,
          "privacy": "public", "synthetic": True, "file": ep["video"]}
    sys.path.insert(0, str(REPO / "backend"))
    from socialpost.instagram import caption as cap  # the exact function the queue item uses

    ig_cap = cap.reel_caption(yt["title"], yt_desc, False, cap.app_tags_for_link(PAGE))
    fb_cap = ig_cap.replace(cap.BIO, links["facebook"])
    return {
        "youtube": yt,
        "instagram": {"caption": ig_cap, "link_in_bio": True, "utm_content": tag_of(links["instagram"]), "via": "social.py instagram reel-add, then the queue",
                      "spec_caption_not_used": pf["instagram"]["intended"]},
        "facebook": {"caption": fb_cap, "via": "the same Reel entry, queued as a Facebook Page Reel", "spec_caption_not_used": pf["facebook"]["intended"]},
        "tiktok": {"caption": fill(pf["tiktok"]["caption"], links), "file": ep["video"]},
    }


# ---------------------------------------------------------------- readiness (read-only)
def whoami() -> dict:
    try:
        r = subprocess.run([PY, str(SOCIAL), "whoami"], capture_output=True, text=True, timeout=180, cwd=str(SOCIAL.parent))
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    out = {}
    for line in r.stdout.splitlines():
        m = re.match(r"^(instagram|facebook)\s+(\w+)\s*(.*)$", line)
        if m:
            out[m.group(1)] = (m.group(2), m.group(3).strip())
    return out


def readiness(platform: str, who: dict | None = None) -> tuple[bool, str]:
    if platform == "youtube":
        try:
            reg = json.loads(YT_CHANNELS.read_text())
        except (OSError, ValueError):
            return False, "scripts/yt-channels.json unreadable"
        ch = (reg.get("channels") or reg).get("purplelink") or {}
        if ch.get("confirmed") is not True:
            return False, "channel 'purplelink' not confirmed in scripts/yt-channels.json"
        if KIND not in (ch.get("kinds") or []):
            return False, f"kind {KIND!r} not registered for the purplelink channel"
        if not Path(os.path.expanduser(ch.get("token", ""))).is_file():
            return False, "no YouTube token (scripts/yt-login.py)"
        return True, f"channel {ch.get('id')} ({ch.get('title')}), token present"
    if platform in ("instagram", "facebook"):
        w = (who or {}).get(platform)
        if not w:
            return False, "social.py whoami gave no answer for it"
        return (w[0] == "ok", f"{w[0]} {w[1]}".strip())
    if platform == "tiktok":
        if TT_PROFILE.resolve() == TT_NL_PROFILE.resolve():
            return False, "profile resolves to the NL account"
        if not TT_PROFILE.exists():
            return False, f"no Purplelink TikTok login ({TT_PROFILE}); the NL profile is never used"
        return True, f"profile {TT_PROFILE}"
    return False, "unknown platform"


# ---------------------------------------------------------------- steps (each returns a result dict)
def step_youtube(ep: dict, pl: dict) -> dict:
    sys.path.insert(0, str(REPO / "scripts"))
    import yt_guard as g  # noqa: PLC0415 (needs the Google client libraries; only a real upload imports it)

    y = pl["youtube"]
    try:
        r = g.guarded_upload(y["channel"], y["kind"], y["file"], y["title"], y["description"], y["tags"], None, y["privacy"], None, None, True)
    except g.UploadCapError as e:
        return {"status": "failed", "error": f"YouTube quota or upload cap: {e}"}
    except (g.ChannelGuardError, g.UploadArgsError) as e:
        return {"status": "failed", "error": f"guard: {e}"}
    except Exception as e:  # noqa: BLE001
        return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:300]}
    return {"status": "posted", "id": r["id"], "url": r["url"], "privacy": r["privacy"], "duplicate": bool(r.get("duplicate"))}


def ensure_reel(ep: dict, pl: dict, yt_id: str) -> tuple[bool, str]:
    """The Reel inbox entry for this YouTube id (idempotent): both Instagram and Facebook are built from it by the queue."""
    if (REELS / yt_id / "entry.json").exists():
        return True, "entry exists"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fh:
        fh.write(pl["youtube"]["description"])
    try:
        r = subprocess.run([PY, str(SOCIAL), "instagram", "reel-add", "--video", ep["video"], f"--youtube-id={yt_id}", "--title", pl["youtube"]["title"],
                            "--description-file", fh.name, "--link", PAGE, f"--utm-content={pl['instagram']['utm_content']}"],
                           capture_output=True, text=True, timeout=1800, cwd=str(SOCIAL.parent))
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"[:300]
    finally:
        Path(fh.name).unlink(missing_ok=True)
    return r.returncode == 0, (r.stdout or r.stderr).strip()[-300:]


def step_reel(platform: str, ep: dict, pl: dict, entry: dict) -> dict:
    yt = (entry.get("posts") or {}).get("youtube") or {}
    if yt.get("status") != "posted" or not yt.get("id"):
        return {"status": "failed", "error": "needs the YouTube upload first (the Reel is built from the YouTube id); retried next run"}
    ok, msg = ensure_reel(ep, pl, yt["id"])
    if not ok:
        return {"status": "failed", "error": f"reel-add: {msg}"}
    return {"status": "queued", "youtube_id": yt["id"], "note": "the social queue posts it under the 2026-10-23 standing approval; --reconcile records the id"}


def step_tiktok(ep: dict, pl: dict) -> dict:
    if not (TT_REPO / "tiktok_upload.py").exists():
        return {"status": "failed", "error": "TikTokPipeline/tiktok_upload.py not found"}
    root = STATE / "tiktok-root"
    out = root / "output"
    out.mkdir(parents=True, exist_ok=True)
    clip = f"onedollar_{ep['date']}"
    (out / f"{clip}.mp4").write_bytes(Path(ep["video"]).read_bytes())
    q = {"date": ep["date"], "posted_ids": [], "candidates": [{"id": clip, "score": 1, "split_screen": f"{clip}.mp4", "title": pl["tiktok"]["caption"][:90],
                                                                  "description": pl["tiktok"]["caption"], "synthetic_media": True}]}
    (out / "post_queue.json").write_text(json.dumps(q, indent=2))
    env = {**os.environ, "TIKTOK_PIPELINE_ROOT": str(root), "TIKTOK_PROFILE_DIR": str(TT_PROFILE), "POST_ONLY_IDS": clip}
    rc = subprocess.run([PY, str(TT_REPO / "tiktok_upload.py")], env=env, cwd=str(TT_REPO)).returncode
    return {"status": "posted" if rc == 0 else "failed", **({} if rc == 0 else {"error": f"tiktok_upload.py exit {rc}"})}


# ---------------------------------------------------------------- reconcile queued Reels
def reconcile(hp: Path) -> int:
    h = load_hist(hp)
    n = changed = 0
    for e in h["episodes"]:
        for plat, tag in (("instagram", "ig-reel"), ("facebook", "fb-reel")):
            p = (e.get("posts") or {}).get(plat)
            if not p or p.get("status") != "queued" or not p.get("youtube_id"):
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", p["youtube_id"].lower()).strip("-")
            for f in sorted(QUEUE.glob(f"*-{tag}-{slug}.md")):
                m = re.search(r"^results: (\{.*\})$", f.read_text(), re.M)
                res = (json.loads(m.group(1)) if m else {}).get(plat) or {}
                if res.get("status") == "posted":
                    e["posts"][plat] = {**p, "status": "posted", "id": res.get("id"), "url": res.get("url"), "posted_at": res.get("posted_at")}
                    n += 1
                    changed += 1
                elif res.get("status") in ("failed", "error"):
                    e["posts"][plat] = {**p, "status": "failed", "error": str(res.get("error"))[:200]}
                    changed += 1
    if changed:
        save_hist(hp, h)
    log(f"reconcile: {n} queued Reel(s) now posted")
    return n


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("day", type=Path, nargs="?")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", choices=PLATFORMS)
    ap.add_argument("--reconcile", action="store_true", help="copy ids and URLs of posted Reels from the queue into history.json")
    ap.add_argument("--data-dir", type=Path, help="with --reconcile and no EPISODE_DIR: the folder holding history.json")
    a = ap.parse_args()
    if a.reconcile and not a.day:
        hp = (a.data_dir or Path("/Volumes/Archive HDD/Video/purplelink-out/one-dollar")) / "history.json"
        reconcile(hp)
        return 0
    if not a.day:
        ap.error("EPISODE_DIR is required")
    ep = json.loads((a.day / "episode.json").read_text())
    hp = hist_path(ep)
    date = ep["date"]
    if ep.get("simulated") and not a.dry_run:
        log("BLOCK: this episode is a SIMULATION (fabricated stats or a scratch data folder); it is never posted")
        return 3
    if PAUSE.exists() and not a.dry_run:
        log(f"paused ({PAUSE}); nothing posted")
        return 1
    if not Path(ep["video"]).is_file():
        log(f"BLOCK: video missing {ep['video']}")
        return 3
    h = load_hist(hp)
    entry = entry_of(h, date)
    if not a.dry_run and entry is None:
        log(f"BLOCK: {date} is not recorded in {hp} (the build ran with --dry-run); run the build without it first")
        return 3
    links = links_for(ep, entry, a.dry_run, hp)
    pl = payloads(ep, links)
    who = whoami() if any(p in ("instagram", "facebook") for p in ([a.only] if a.only else PLATFORMS)) else {}
    todo = [a.only] if a.only else PLATFORMS

    if a.dry_run:
        print(f"\n{'SIMULATION: ' if ep.get('simulated') else ''}DRY RUN for {date} (day {ep['day']}): nothing is posted, history is untouched\nvideo: {ep['video']}")
        for p in todo:
            ok, why = readiness(p, who)
            print(f"\n=== {p.upper()}  [{'READY' if ok else 'MISSING'}] {why}")
            if p == "youtube":
                y = pl["youtube"]
                print(f"title ({len(y['title'])} chars): {y['title']}\nprivacy: {y['privacy']}  kind: {y['kind']}  synthetic-content flag: {y['synthetic']}  tags: {', '.join(y['tags'])}\ndescription:\n{y['description']}")
                if ok:
                    r = subprocess.run([PY, str(YT_UPLOAD), "--channel", "purplelink", "--kind", KIND, y["file"], "--title", y["title"], "--description", y["description"],
                                        "--privacy", "public", "--synthetic", "--dry-run"], capture_output=True, text=True, timeout=180)
                    print("guard check:", (r.stdout or r.stderr).strip().splitlines()[1] if r.returncode == 0 and len((r.stdout or '').splitlines()) > 1 else (r.stdout + r.stderr).strip()[-300:])
            elif p in ("instagram", "facebook"):
                x = pl[p]
                print(f"caption the queue will post (built by socialpost from the YouTube title and description):\n{x['caption']}\n[{x['via']}]")
                if p == "instagram":
                    print(f"tracking tag passed to reel-add: {x['utm_content']}")
                else:
                    print("note: the Facebook item's own tag is <youtube id>-fb-reel (set by the engine); the hub link above is shown for reference")
                print(f"spec caption, not used (the queue builds captions from the YouTube text): {x['spec_caption_not_used']!r}")
            else:
                print(f"caption: {pl['tiktok']['caption']}")
            print(f"tracked link ({p}): {links[p]}")
        if not a.only:   # the four text platforms go through the social queue (socialpost.onedollar), scheduled 18:30 ET
            r = subprocess.run([PY, str(SOCIAL), "onedollar", str(a.day), "--dry-run"], capture_output=True, text=True, timeout=180, cwd=str(SOCIAL.parent))
            print("\n" + (r.stdout + r.stderr).strip())
        return 0

    rc = 0
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "post.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log("another posting run is in progress; stopping")
            return 1
        for p in todo:
            cur = ((entry_of(load_hist(hp), date) or {}).get("posts") or {}).get(p) or {}
            if cur.get("status") in ("posted", "queued"):
                log(f"{p}: already {cur['status']} ({cur.get('url') or cur.get('id') or cur.get('youtube_id') or ''}); skipped")
                continue
            ok, why = readiness(p, who)
            if not ok:
                log(f"{p}: MISSING, skipped ({why})")
                record(hp, date, p, status="missing", error=why)
                continue
            entry = entry_of(load_hist(hp), date)
            res = (step_youtube(ep, pl) if p == "youtube" else step_reel(p, ep, pl, entry) if p in ("instagram", "facebook") else step_tiktok(ep, pl))
            record(hp, date, p, **res)
            log(f"{p}: {res['status']} {res.get('url') or res.get('error') or ''}")
            if res["status"] == "failed":
                rc = 1
    reconcile(hp)
    return rc


if __name__ == "__main__":
    sys.exit(main())
