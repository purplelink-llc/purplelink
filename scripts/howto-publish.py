#!/usr/bin/env python3
"""Publish a built problem-and-fix video: the 16:9 tutorial (public, Test & Compare A/B/C) and the 9:16 Short
(public, thumbnail A, linking to the tutorial). Records the ledger, advances the rotation, logs the change.

    python3 scripts/howto-publish.py <slug> [--dry-run]
    python3 scripts/howto-publish.py --retry-abtests      # start queued A/B/C tests only

Both cuts upload through the YouTube Data API with the channel guard (scripts/yt_guard.py, Purplelink token in
~/.config/purplelink/). Only the A/B/C thumbnail test needs YouTube Studio in the automation Chrome (port 9340), as the
API has no Test & Compare call: when that Chrome is signed out the video still goes out with thumbnail A, and the test
waits in ~/.purplelink/howto/abtest-pending.json until a later run (or --retry-abtests) can start it.

Refuses unless scripts/howto_gate.py passes and video/out/howto/<slug>/ holds both cuts and all three thumbnails.
A kill switch file at ~/.purplelink/howto/PAUSE stops every publish. Links are tagged utm_source=youtube, utm_medium=video|short,
utm_campaign=howto-link-test, utm_content=<slug> (the Short adds -short) for the link placement test.
Affiliate line (scripts/howto_affiliate.py): off unless ~/.purplelink/howto/AFFILIATE_ON exists; at most one, on the
tutorial only, after the app's own link, with a disclosure as the description's first line. Never on the Short or Reel.
"""
from __future__ import annotations
import datetime as dt, json, os, re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VIDEO = REPO / "video"
PY = "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"
PAUSE = Path.home() / ".purplelink" / "howto" / "PAUSE"
LEDGER = VIDEO / "howto" / "ledger.json"
ROTATION = VIDEO / "howto" / "rotation.json"
CHANGELOG = Path.home() / ".purplelink" / "insights" / "changelog" / "log_change.py"
ABTEST_PENDING = Path.home() / ".purplelink" / "howto" / "abtest-pending.json"
ABTEST_MAX_AGE_DAYS = 14  # a test queued longer than this is dropped (the video's first weeks are what it measures)
CHANNEL = "purplelink"  # registry key in scripts/yt-channels.json


LINK_TEST_START = dt.date(2026, 10, 20)  # switchback test howto-link-placement, 28 days, review 2026-11-17
LINK_TEST_END = dt.date(2026, 11, 18)  # last switchback day; decided 2026-11-18: keep arm A


def eastern_today() -> dt.date:
    """The test's day boundary is US Eastern, whatever timezone this Mac is in."""
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("America/New_York")).date()


def link_arm(day: dt.date) -> str:
    """Switchback by day-of-month: odd days are arm B (tracked link as the description's first line),
    even days are arm A (link stays after the app paragraph). Pinned comments were not possible while uploads
    went through the Studio browser (yt-upload.py, until 2026-12-16), so arm B means "first line only". The test ran from LINK_TEST_START to LINK_TEST_END; outside it every day is arm A."""
    if day < LINK_TEST_START or day > LINK_TEST_END:
        return "A"
    return "B" if day.day % 2 == 1 else "A"


def tagged(page: str, medium: str, slug: str) -> str:
    """Tracked link. utm_content is the video's slug (the video id is not known before upload); the ledger maps
    slug to long_id and short_id. The Short's slug carries a -short suffix."""
    return (f"{page}?utm_source=youtube&utm_medium={medium}&utm_campaign=howto-link-test"
            f"&utm_content={slug}")


def hub_links(sb: dict, hub=None) -> dict:
    """Each cut gets its own utm_content from the marketing hub (scripts/hub/hub.py make_utm), checked against every
    tag already in use: the long video <slug>, the Short <slug>-short (the link test's names, kept until it ends on
    2026-11-17) and the Instagram Reel <slug>-reel. A taken name gets -2, -3 ... Returns {"long", "short"} (links) and
    {"long_tag", "short_tag", "reel_tag"}."""
    if hub is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("hub", REPO / "scripts" / "hub" / "hub.py")
        hub = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hub)
    p = hub.paths()
    page, app = sb["page"], str(sb.get("app") or "")
    common = {"source": "youtube", "campaign": "howto-link-test"}
    long_url = hub.make_utm(p, page, app, "youtube", medium="video", content=sb["id"], **common)
    long_tag = re.search(r"utm_content=([\w.\-]+)", long_url).group(1)
    short_url = hub.make_utm(p, page, app, "youtube-short", medium="short", content=f"{long_tag}-short", **common)
    short_tag = re.search(r"utm_content=([\w.\-]+)", short_url).group(1)
    reel = hub.make_utm(p, page, app, "instagram", source="instagram", medium="social", campaign="ig-reel",
                        content=f"{long_tag}-reel")
    reel_tag = re.search(r"utm_content=([\w.\-]+)", reel).group(1)
    tags = {long_tag, short_tag, reel_tag}
    if len(tags) != 3:
        raise SystemExit(f"tracking tags collide ({long_tag}, {short_tag}, {reel_tag}); not publishing")
    return {"long": long_url, "short": short_url, "long_tag": long_tag, "short_tag": short_tag, "reel_tag": reel_tag}


TRENDS_ROOT = Path(os.environ.get("TRENDS_ROOT", "/Volumes/Extreme SSD/TikTokPipeline"))
FALLBACK_TAGS = ["macos", "mactips", "techtips"]


# Content tag per app: what this video is about, after the two core tags (mac, macos).
APP_TAGS = {
    "moderntex": ["latex"], "legroom": ["macstorage"], "outbound-veil": ["dataprivacy"], "penpause": ["dataprivacy"],
    "panely": ["windowmanagement"], "summonly": ["spotlight"], "tapefolio": ["transcription"],
    "keyfeel": ["typingsounds"], "batterymeter": ["macbattery"], "vitae": ["academiclife"],
    "paper-review": ["academicwriting"], "scholar-utility-belt": ["googlescholar"],
    "modernpaper": ["pdf"],
}


def content_tags(sb: dict) -> list[str]:
    """Per-video content tags: the app's tag, plus #overleaf when the storyboard mentions it."""
    tags = list(APP_TAGS.get(str(sb.get("app", "")).lower(), []))
    if "overleaf" in json.dumps(sb).lower() and "overleaf" not in tags:
        tags.append("overleaf")
    return tags[:2]


def trend_tags(sb: dict, short: bool) -> str:
    """Hashtags for the description from the shared trends system (topic mac_howto, YouTube list):
    2 core, the video's content tags, then trending. YouTube shows the first three above the title,
    so core + content come first; the Short gets 3 and then #shorts, the long video 4."""
    tags = list(FALLBACK_TAGS)
    try:
        r = subprocess.run([PY, "-m", "shared_media.trends.cli", "assemble", "--topic", "mac_howto",
                            "--platform", "youtube", "--content", ",".join(content_tags(sb))],
                           cwd=TRENDS_ROOT, capture_output=True, text=True, timeout=60)
        got = r.stdout.split()
        if r.returncode == 0 and got:
            tags = got
    except Exception:
        pass
    if "latex" not in json.dumps(sb).lower():
        tags = [t for t in tags if t not in ("latex", "overleaf")]
    tags = [t for t in tags if t != "shorts"][:3 if short else 4]
    if short:
        tags.append("shorts")
    return " ".join(f"#{t}" for t in tags)


def yt_safe(cmd: str) -> str:
    """Studio refuses a description with < or > ("Angled brackets aren't allowed"), which left the 2026-10-18 upload
    a draft. A trailing "> file" redirect becomes a note in words; any other bracket is dropped."""
    m = re.match(r"^(.*?)\s*>\s*(\S+)$", cmd)
    if m:
        cmd = f"{m.group(1)}   (save the output as {m.group(2)}, as in the video)"
    return cmd.replace("<", "").replace(">", "")


def descriptions(sb: dict, long_url: str | None, arm: str = "A", links: dict | None = None,
                 affiliate: dict | None = None) -> tuple[str, str]:
    """links: hub_links(sb) (the publish path); without it the link test's default tags are used (dry runs, tests).
    affiliate: howto_affiliate.line_for(sb) or None. It only touches the long description: its line goes right after
    the app paragraph (so our own link always comes first) and its disclosure becomes the first line."""
    links = links or {"long": tagged(sb["page"], "video", sb["id"]),
                      "short": tagged(sb["page"], "short", sb["id"] + "-short")}
    scenes = sb["scenes"]
    hook = next(s for s in scenes if s["type"] == "hook")
    cause = next((s for s in scenes if s["type"] == "cause"), None)
    cmds = [yt_safe(l[2:]) for s in scenes if s["type"] == "steps" for l in s.get("lines", []) if l.startswith("$ ")]
    app = next(s for s in scenes if s["type"] == "app")
    lead = hook["title"] if hook["title"].rstrip()[-1:] in ".?!" else hook["title"] + "."  # no "?." after a question
    opener = f"{lead} {hook.get('sub', '')}".strip()
    parts = [opener]
    if cause:
        parts.append(cause["text"])
    if cmds:
        parts.append("The fix, in Terminal:\n" + "\n".join(cmds))
    link = links["long"]
    if arm == "B":
        parts.append(f"{app['name']}: {app['line']}")
    else:
        parts.append(f"{app['name']}: {app['line']}\n{link}")
    if affiliate:
        parts.append(affiliate["line"])
    if sb.get("sources"):
        parts.append("Where this comes up:\n" + "\n".join(sb["sources"]))
    parts.append(trend_tags(sb, short=False))
    if arm == "B":
        parts.insert(0, f"{app['name']}: {link}")
    if affiliate:
        parts.insert(0, affiliate["disclosure"])
    long_d = "\n\n".join(parts)
    short_parts = [opener]
    if cmds:
        short_parts.append("\n".join(cmds))
    if long_url:
        short_parts.append(f"Full walkthrough: {long_url}")
    short_parts.append(f"{app['name']}: {links['short']}")
    short_parts.append(trend_tags(sb, short=True))
    return long_d, "\n\n".join(short_parts)


def _guard():
    sys.path.insert(0, str(REPO / "scripts"))
    import yt_guard
    return yt_guard


def upload(file: Path, kind: str, title: str, desc: str, thumbnail: Path, guard=None) -> str:
    """Upload through the YouTube Data API behind every channel guard check (yt_guard.guarded_upload): kind allowed for
    the channel, token identity, private-first insert, landed-on-channel check, then public. A same-title upload from
    the last 24 h is reused, so a rerun after a failure never uploads twice. Studio (yt-upload.py) did this until
    2026-12-16 and stopped every publish whenever the automation Chrome was signed out."""
    guard = guard or _guard()
    try:
        r = guard.guarded_upload(CHANNEL, kind, file, title, desc, privacy="public", thumbnail=str(thumbnail))
    except Exception as e:  # guard refusal, quota or upload cap, network: nothing published for this cut
        raise SystemExit(f"upload failed for {file.name}: {type(e).__name__}: {str(e)[:300]}")
    if r.get("privacy") != "public":
        raise SystemExit(f"upload of {file.name} ({r.get('id')}) is {r.get('privacy')}, not public")
    print(f"uploaded {file.name}: {r['url']} on {r.get('channel_title')} "
          f"({'same-title upload reused' if r.get('duplicate') else 'new'}; thumbnail {r.get('thumbnail')})")
    return r["id"]


def start_abtest(video_id: str, thumbs: list[Path], run=subprocess.run) -> dict:
    """Start Test & Compare in Studio (scripts/yt-abtest.py, automation Chrome). Never fails the publish."""
    try:
        r = run([PY, str(REPO / "scripts" / "yt-abtest.py"), "start", video_id, *map(str, thumbs)],
                capture_output=True, text=True, timeout=1200)
        return {"started": r.returncode == 0, "detail": ((r.stdout or "") + (r.stderr or "")).strip()[-300:]}
    except Exception as e:
        return {"started": False, "detail": f"{type(e).__name__}: {e}"[:300]}


def _read_pending(path: Path) -> list:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return []


def queue_abtest(video_id: str, slug: str, thumbs: list[Path], reason: str, today: dt.date, path: Path = ABTEST_PENDING):
    items = [i for i in _read_pending(path) if i.get("video_id") != video_id]
    # resolve(): video/out is a symlink in a worktree that is removed after the run; keep the real HDD path
    items.append({"video_id": video_id, "slug": slug, "thumbs": [str(Path(t).resolve()) for t in thumbs],
                  "queued": today.isoformat(), "reason": reason[-200:]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=1) + "\n")


def retry_pending_abtests(today: dt.date, skip=(), path: Path = ABTEST_PENDING, start=start_abtest) -> dict:
    """Try each queued test once. Started ones leave the queue; ones older than ABTEST_MAX_AGE_DAYS or whose
    thumbnails are gone are dropped with a line; the rest stay for the next run. Returns {video_id: outcome}."""
    items = _read_pending(path)
    if not items:
        return {}
    keep, outcome = [], {}
    for i in items:
        vid = i.get("video_id", "")
        if vid in skip:
            keep.append(i)
            continue
        try:
            age = (today - dt.date.fromisoformat(i["queued"])).days
        except (KeyError, ValueError):
            age = ABTEST_MAX_AGE_DAYS + 1
        thumbs = [Path(t) for t in i.get("thumbs", [])]
        if age > ABTEST_MAX_AGE_DAYS or len(thumbs) != 3 or not all(t.exists() for t in thumbs):
            print(f"A/B test for {vid} dropped from the queue (queued {i.get('queued')}, thumbnails present: "
                  f"{len(thumbs) == 3 and all(t.exists() for t in thumbs)})")
            outcome[vid] = "dropped"
            continue
        r = start(vid, thumbs)
        if r["started"]:
            outcome[vid] = "started"
            print(f"A/B test started for {vid} (queued {i['queued']})")
        else:
            outcome[vid] = "still queued"
            keep.append(dict(i, reason=r["detail"][-200:]))
    path.write_text(json.dumps(keep, indent=1) + "\n")
    return outcome


def _mark_ledger_abtests(outcome: dict, today: dt.date):
    if not outcome or not LEDGER.exists():
        return
    ledger = json.loads(LEDGER.read_text())
    changed = False
    for e in ledger:
        o = outcome.get(e.get("long_id"))
        if o in ("started", "dropped"):
            e["abtest"] = f"{o} {today.isoformat()}"
            changed = True
    if changed:
        LEDGER.write_text(json.dumps(ledger, indent=1) + "\n")


def captions_args(video_id: str, srt: Path) -> list[str]:
    """yt-captions.py argv. YouTube ids may start with "-" (-7GnRgjBu8s, 2026-11-09), which argparse reads as an
    option, so the options go first and the positionals after a "--" separator."""
    return ["--channel", "purplelink", "--", video_id, str(srt)]


def reel_args(short_file: Path, short_id: str, title: str, desc_file: str, page: str, long_id: str,
              utm_content: str = "") -> list[str]:
    """social.py instagram reel-add argv. Ids ride in --opt=value form so a leading "-" stays the option's value."""
    return ["instagram", "reel-add", "--video", str(short_file), f"--youtube-id={short_id}", "--title", title,
            "--description-file", desc_file, "--link", page, f"--also={long_id}",
            *([f"--utm-content={utm_content}"] if utm_content else [])]


def add_captions(video_id: str, srt: Path) -> dict:
    """Caption track from the build's .srt (video/src/howto/srt.js) via scripts/yt-captions.py (channel-guarded).
    Never fails the publish: a missing file, refusal or API error is reported and recorded, the video stays up."""
    if not srt.exists():
        print(f"captions: {srt.name} missing (built before captions existed?); skipped")
        return {"skipped": "no srt"}
    r = subprocess.run([PY, str(REPO / "scripts" / "yt-captions.py"), *captions_args(video_id, srt)],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print(f"captions: not added to {video_id} (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}")
        return {"error": f"exit {r.returncode}"}
    try:
        res = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        res = {"raw": r.stdout.strip()[-200:]}
    print(f"captions: {video_id}: {res}")
    return res


def add_reel(short_file: Path, short_id: str, title: str, desc: str, page: str, long_id: str, utm_content: str = "") -> dict:
    """Hand the Short to the Instagram Reel inbox (backend/socialpost/instagram, Ben's 2026-10-23 request): the 9:16
    cut becomes the Purplelink Instagram Reel, queued and vetted by the social pipeline. Never fails the publish."""
    import tempfile
    social = REPO / "backend" / "scripts" / "social.py"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fh:
        fh.write(desc)
    try:
        r = subprocess.run([PY, str(social), *reel_args(short_file, short_id, title, fh.name, page, long_id, utm_content)],
                           capture_output=True, text=True, timeout=1800)
    except Exception as e:
        print(f"instagram: Reel not added ({type(e).__name__}); the channel scan will flag it")
        return {"error": type(e).__name__}
    finally:
        Path(fh.name).unlink(missing_ok=True)
    out = (r.stdout or r.stderr).strip()[-300:]
    print(f"instagram: {out}")
    return {"ok": r.returncode == 0, "utm_content": utm_content}


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--retry-abtests" in sys.argv:
        _mark_ledger_abtests(retry_pending_abtests(eastern_today()), eastern_today())
        return 0
    if not args:
        sys.exit(__doc__)
    slug = args[0]
    dry = "--dry-run" in sys.argv
    if PAUSE.exists():
        print(f"paused: {PAUSE} exists; nothing published")
        return 3
    sbp = VIDEO / "storyboards" / "howto" / f"{slug}.json"
    sb = json.loads(sbp.read_text())
    if subprocess.run([PY, str(REPO / "scripts" / "howto_gate.py"), str(sbp)]).returncode != 0:
        raise SystemExit("gate failed: not publishing")
    out = VIDEO / "out" / "howto" / slug
    files = {k: out / f"{slug}-{k}" for k in ("16x9.mp4", "9x16.mp4", "thumb-A.jpg", "thumb-B.jpg", "thumb-C.jpg")}
    missing = [str(p) for p in files.values() if not p.exists()]
    if missing:
        raise SystemExit(f"missing build output: {missing}")
    arm = link_arm(eastern_today())
    links = hub_links(sb)
    try:   # the affiliate line is optional: any problem with it means no line, never a missed publish
        import howto_affiliate
        affiliate = howto_affiliate.line_for(sb)
    except Exception as e:
        print(f"affiliate line skipped: {e}")
        affiliate = None
    long_d, _ = descriptions(sb, None, arm, links, affiliate)
    if not dry:   # the rendered-video check (pops, freezes, contrast) must pass for both cuts before anything uploads
        vq = [PY, str(REPO / "scripts" / "howto_gate.py"), str(sbp)]
        for k in ("16x9.mp4", "9x16.mp4"):
            vq += ["--video", str(files[k])]
        if subprocess.run(vq).returncode != 0:
            raise SystemExit("video check failed: not publishing")
    if dry:
        print(f"--- link placement arm {arm} (Eastern date {eastern_today()})")
        print("--- long title\n" + sb["title"] + "\n--- long description\n" + long_d)
        print("--- short title\n" + sb["short_title"] + "\n--- short description\n"
              + descriptions(sb, "https://youtu.be/XXXXXXXXXXX", arm, links)[1])
        print(f"--- affiliate: {affiliate['program'] + ' (' + affiliate['offer'] + ')' if affiliate else 'none'}")
        print(f"--- tags: long {links['long_tag']}, Short {links['short_tag']}, Reel {links['reel_tag']}")
        return 0
    thumbs = [files["thumb-A.jpg"], files["thumb-B.jpg"], files["thumb-C.jpg"]]
    long_id = upload(files["16x9.mp4"], "howto", sb["title"], long_d, files["thumb-A.jpg"])
    _, short_d = descriptions(sb, f"https://youtu.be/{long_id}", arm, links)
    short_id = upload(files["9x16.mp4"], "howto-short", sb["short_title"], short_d, files["thumb-A.jpg"])
    ab = start_abtest(long_id, thumbs)
    if ab["started"]:
        abtest = "started"
    else:
        queue_abtest(long_id, slug, thumbs, ab["detail"], eastern_today())
        abtest = "queued"
        print(f"A/B test not started ({ab['detail'][-160:]}); queued in {ABTEST_PENDING}, the video is up with thumbnail A")
    captions = {"long": add_captions(long_id, out / f"{slug}-16x9.srt"),
                "short": add_captions(short_id, out / f"{slug}-9x16.srt")}
    instagram = add_reel(files["9x16.mp4"], short_id, sb["short_title"], short_d, sb["page"], long_id, links["reel_tag"])
    today = eastern_today().isoformat()
    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else []
    ledger.append({"slug": sb["id"], "app": sb["app"], "date": today, "title": sb["title"],
                   "long_id": long_id, "short_id": short_id, "link_arm": arm,
                   "link_utm_content": links["long_tag"], "short_utm_content": links["short_tag"],
                   "affiliate": {"program": affiliate["program"], "offer": affiliate["offer"]} if affiliate else None,
                   "sources": sb.get("sources", []), "captions": captions,
                   "instagram": instagram, "upload": "api", "abtest": abtest})
    LEDGER.write_text(json.dumps(ledger, indent=1) + "\n")
    rot = json.loads(ROTATION.read_text())
    if rot["cycle"][rot["next"] % len(rot["cycle"])] == sb["app"]:
        rot["next"] = (rot["next"] + 1) % len(rot["cycle"])
        ROTATION.write_text(json.dumps(rot, indent=1) + "\n")
    if CHANGELOG.exists():
        subprocess.run([PY, str(CHANGELOG), "add", "--date", today, "--area", "content",
                        "--what", f"Daily how-to video published: {sb['title']} (long {long_id}, Short {short_id})",
                        "--affected", f"youtube visits (utm_campaign=howto-link-test) to {sb['page']}; views of {long_id} and {short_id}",
                        "--comparison", "other apps' pages and earlier how-to videos",
                        "--metric", "views, utm_campaign=howto-link-test sessions and trials"], check=False)
    _mark_ledger_abtests(retry_pending_abtests(eastern_today(), skip={long_id}), eastern_today())
    print(f"published: https://youtu.be/{long_id} (A/B/C test {abtest}) and https://youtube.com/shorts/{short_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
