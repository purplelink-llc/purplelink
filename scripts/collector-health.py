#!/usr/bin/env python3
"""One-screen health check for the daily collectors.

Installed as a local copy at ~/.purplelink/collector-health.py so it still runs, and
says so, when the external SSD is not mounted.

  python3 collector-health.py             # print the table, write ~/.purplelink/collector-health.json
  python3 collector-health.py --notify    # also post one macOS notification per new problem per day

Checks, read-only:
  * photo stats (stats-collect.py): last day recorded, platforms failing two days or more
  * traffic dashboard: last good run, how old its data is
  * marketplaces (Etsy, Payhip, Gumroad): per-site age and status
  * launchd jobs: loaded, and last exit code
  * short-video pipeline tokens (Instagram, Facebook): dead, paused or not checked lately
  * the SSD itself
  * BallSim's daily 3D clip: skipped days (posted 2D only) and why
The daily-update task reads collector-health.json, so a dead collector shows up in the
morning report instead of as a quiet gap.
"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
VOL = Path("/Volumes/Extreme SSD/Purplelink LLC")
PHOTO_HISTORY = VOL / "photo-licensing-workspace" / "stats" / "history.json"
TRAFFIC = HOME / ".purplelink" / "traffic"
OUT = HOME / ".purplelink" / "collector-health.json"
STATE = HOME / ".purplelink" / "collector-health-state.json"
# Written by TikTokPipeline/posters/token_alert.py (every post outcome, and ops/token_health.py at 05:45 and 17:45).
TOKENS = HOME / ".tiktok_pipeline" / "token_status.json"

# label -> what it collects. Only jobs that produce data for the business.
JOBS = {
    "llc.purplelink.photostats": "photo stats sweep",
    "com.benampel.purplelink-traffic.daily": "traffic dashboard",
    # "com.purplelink.subscriber-tracking" and "com.purplelink.muscleonglp-tiktok" unloaded on purpose (Ben, 2026-10-31).
    "com.tiktokpipeline.daily": "TikTok pipeline",
    # "com.socialgrowth.streamanalytics" retired 2026-10-19 (Ben): the 24/7 stream became uploaded ambient videos.
    "com.benampel.home-backup": "home backup",
    "com.purplelink.token-health": "pipeline token check",
}
STALE_H = 36
now = dt.datetime.now()
problems = []          # (key, message)
rows = []              # (area, status, detail)


def add(area, status, detail, key=None, problem=None):
    rows.append((area, status, detail))
    if status != "ok" if problem is None else problem:
        problems.append((key or area, f"{area}: {detail}"))


def photo_sweep_hour(default=7):
    """Hour of the daily photo stats sweep, read from its launchd job so a schedule change is followed."""
    try:
        import plistlib
        plist = Path.home() / "Library/LaunchAgents/llc.purplelink.photostats.plist"
        cal = plistlib.loads(plist.read_bytes()).get("StartCalendarInterval") or {}
        cal = cal[0] if isinstance(cal, list) else cal
        return int(cal.get("Hour", default))
    except Exception:  # noqa: BLE001 - a missing or odd plist falls back to 07:00
        return default


def age_h(ts):
    return (now - ts).total_seconds() / 3600


# --- SSD
ssd = VOL.exists()
add("SSD", "ok" if ssd else "DOWN", "mounted" if ssd else "Extreme SSD is not mounted; photo stats and the repo scripts cannot run")

# --- photo stats
if ssd and PHOTO_HISTORY.exists():
    try:
        hist = json.loads(PHOTO_HISTORY.read_text())
        last = hist[-1]
        d = dt.date.fromisoformat(last["date"])
        days_old = (now.date() - d).days
        oks = sorted(k for k, v in last["platforms"].items() if v.get("ok"))
        status = "ok" if days_old == 0 else ("late" if days_old == 1 and now.hour < 10 else "STALE")
        # Yesterday's day before the morning sweep has run is expected, not a fault: the 04:33 dashboard export read it
        # as "late" and listed "Photo stats needs a look" every morning (2026-11-14). Only a missed sweep counts, so it
        # becomes a problem from the sweep's own hour (launchd StartCalendarInterval) until it is fixed or turns STALE.
        before_sweep = status == "late" and now.hour < photo_sweep_hour()
        add("photo stats", "ok" if before_sweep else status,
            f"last day {d:%b %-d} ({days_old}d old), {len(oks)} of {len(last['platforms'])} platforms read"
            + ("; today's sweep has not run yet" if before_sweep else ""))
        # A platform is flagged when its latest read failed with "not signed in" (that never fixes itself), or when it
        # failed in each of the last two recorded days for any other reason.
        streak, done = {}, set()
        for h in hist[-3:][::-1]:
            for k, v in h["platforms"].items():
                if k in done:
                    continue
                if v.get("ok"):
                    done.add(k)
                else:
                    streak[k] = streak.get(k, 0) + 1
        latest = hist[-1]["platforms"]
        def signin(k):
            return "not signed in" in (latest.get(k, {}).get("error") or "").lower()
        needs_login = sorted(k for k, n in streak.items() if n and latest.get(k, {}).get("ok") is False and signin(k))
        # Only platforms the latest sweep still reads: one dropped from the sweep (Getty, 2026-10-18) is not failing.
        other = sorted(k for k, n in streak.items() if n and n >= 2 and k in latest and k not in needs_login)
        if needs_login:
            add("photo platforms", "FAILING",
                "sign-in expired for " + ", ".join(needs_login) + ". Sales there are not being read. Fix: run "
                "python3 scripts/stats-collect.py --login (in the Purplelink LLC folder), sign in, close the window, "
                "then bash ~/.purplelink/photostats-run.sh --force",
                key="photo-platforms:login:" + ",".join(needs_login))
        if other:
            add("photo platforms", "FAILING", "failing 2+ days: " + ", ".join(other), key="photo-platforms:" + ",".join(other))
        if not needs_login and not other:
            add("photo platforms", "ok", "no platform failing")
        lr = VOL / "photo-licensing-workspace" / "stats" / "last-run.json"
        if lr.exists():
            s = json.loads(lr.read_text())
            add("last sweep", "ok" if s["ok"] else "FAILING",
                f"{s['date']}: {len(s['ok'])} ok, {len(s['failed'])} failed, {s['seconds']}s, network wait {s['network_wait_s']}s")
    except Exception as e:
        add("photo stats", "ERROR", f"{type(e).__name__}: {e}")
else:
    add("photo stats", "ERROR" if ssd else "unknown", "history.json not readable")

# --- per-sale ledgers (scripts/sales-ledgers.py rewrites each file on every successful run, right after the sweep)
# Itemized sales on the dashboard come only from these files. On 2026-10-20 the sweep failed and FAA's order list
# went stale without any warning, so a $2.00 order was missing from the daily ledger. Flag any ledger not rewritten
# within STALE_H; the fix is the same as for a failed sweep.
# faa-sales.csv left this list 2026-12-18: FAA is entered by hand monthly, so its ledger no longer changes daily.
LEDGERS = {"adobe-sales.csv": "Adobe Stock sales",
           "shutterstock-days.csv": "Shutterstock days"}
if ssd:
    an = VOL / "photo-licensing-workspace" / "analytics"
    for fname, what in LEDGERS.items():
        f = an / fname
        if not f.exists():
            add(f"ledger {what}", "MISSING", f"{fname} has never been written", key=f"ledger:{fname}")
            continue
        t = dt.datetime.fromtimestamp(f.stat().st_mtime)
        a = age_h(t)
        add(f"ledger {what}", "ok" if a < STALE_H else "STALE",
            f"last written {t:%Y-%m-%d %H:%M} ({a:.0f}h ago)" + ("" if a < STALE_H else
            "; itemized sales are not being read. Fix: bash ~/.purplelink/photostats-run.sh --force"),
            key=f"ledger:{fname}")

# --- traffic dashboard
try:
    h = json.loads((TRAFFIC / "history.json").read_text())
    t = dt.datetime.fromisoformat(h["lastRun"]).astimezone().replace(tzinfo=None)
    a = age_h(t)
    add("traffic dashboard", "ok" if a < STALE_H else "STALE", f"last run {t:%Y-%m-%d %H:%M} ({a:.0f}h ago)")
except Exception as e:
    add("traffic dashboard", "ERROR", f"{type(e).__name__}: {e}")

# --- Cambium (cambiumgoods.com, 2026-12-19): beacon counts, waitlist counts and Search Console, all in the traffic run
try:
    cb = (json.loads((TRAFFIC / "history.json").read_text()).get("sites") or {}).get("cambium")
    if cb is None:
        add("Cambium site", "unknown", "not collected yet (the traffic run adds it)", problem=False)
    else:
        bits, bad = [], False
        if cb.get("error"):
            bits.append(f"visits: {cb['error'][:60]}"); bad = True
        if cb.get("waitlistError"):
            bits.append(f"waitlist counts: {cb['waitlistError'][:60]}"); bad = True
        elif cb.get("waitlist"):
            bits.append(f"{cb['waitlist']['confirmed']} on the waitlist")
        g = cb.get("gscStatus")
        if g and g != "ok":
            bits.append(f"search: {g}")
            bad = bad or g != "waiting for access"   # waiting on a person adding the service account is not a fault
        add("Cambium site", "ERROR" if bad else "ok", "; ".join(bits) or "ok", key="cambium-site", problem=bad)
except Exception as e:
    add("Cambium site", "ERROR", f"{type(e).__name__}: {e}", key="cambium-site")

# --- marketplaces
try:
    m = json.loads((TRAFFIC / "marketplaces.json").read_text())
    for site, st in m.get("status", {}).items():
        asof = m.get("asOf", {}).get(site)
        # Gumroad and ExtensionPay are read through their APIs, which record their time in the traffic ledger's
        # marketplaceMeta rather than in marketplaces.json; use whichever is newer.
        try:
            api = (json.loads((TRAFFIC / "history.json").read_text()).get("marketplaceMeta", {}).get(site) or {})
            if api.get("api") == "ok" and api.get("asOf") and (not asof or api["asOf"] > asof):
                asof = api["asOf"]
        except Exception:
            pass
        a = age_h(dt.datetime.fromisoformat(asof).astimezone().replace(tzinfo=None)) if asof else 9999
        ok = st == "ok" and a < STALE_H
        add(f"marketplace {site}", "ok" if ok else "FAILING", f"{st}; last good read {a:.0f}h ago" if a < 9000 else f"{st}; never read")
except Exception as e:
    add("marketplaces", "ERROR", f"{type(e).__name__}: {e}")

# --- pipeline tokens (NL, BallSim, MuscleOnGLP). On 2026-10-28 Meta killed the NL and BallSim Instagram sessions and
# 36 Reels missed Instagram over four days before anyone looked. A token whose posting job is paused is listed but is
# not a problem; a status file not updated in STALE_H means the twice-daily check itself stopped.
try:
    toks = json.loads(TOKENS.read_text())
    newest = None
    for key, e in sorted(toks.items()):
        plat, acct = key.split(":", 1)
        checked = dt.datetime.fromisoformat(e["checked"]).astimezone().replace(tzinfo=None) if e.get("checked") else None
        newest = max(newest, checked) if newest and checked else (checked or newest)
        if e.get("ok", True):
            add(f"token {plat} {acct}", "ok", "works")
            continue
        since = dt.datetime.fromisoformat(e["since"]).astimezone().replace(tzinfo=None) if e.get("since") else None
        when = f"dead since {since:%b %d %H:%M}" if since else "dead"
        if e.get("paused"):
            add(f"token {plat} {acct}", "paused", f"{when}; its posting job is paused, so nothing is waiting", problem=False)
        else:
            add(f"token {plat} {acct}", "DEAD", f"{when}; posts are waiting. Fix: new Graph API Explorer token, then "
                "python3 \"/Volumes/Extreme SSD/TikTokPipeline/ops/ig_fb_install.py\"", key=f"token:{key}")
    if newest is None or age_h(newest) >= STALE_H:
        add("token check", "STALE", "token_status.json not updated in 36 h; is com.purplelink.token-health loaded?",
            key="token-check-stale")
except FileNotFoundError:
    add("token check", "MISSING", f"{TOKENS} not found; the token check has never run", key="token-check-missing")
except Exception as e:
    add("token check", "ERROR", f"{type(e).__name__}: {e}")

# --- BallSim daily 3D clip (BallSimPipeline/blender/daily3d). When posting is on and the night's clip did not make
# the morning queue, queue_hook.merge writes skipped.json at 04:40; it shows here so a 2D-only day is never silent
# (2026-11-04: three nights in a row posted no 3D clip and nothing said so). Not a "problem": merge already notified.
B3D = Path("/Volumes/Extreme SSD/TikTokPipeline/BallSimPipeline/output/blender3d")
if ssd and B3D.exists():
    try:
        mode3d = (B3D / "MODE").read_text().strip() if (B3D / "MODE").exists() else "render"
        day = B3D / now.strftime("%Y-%m-%d")
        if mode3d != "post":
            add("BallSim 3D", "ok", f"posting is {mode3d}")
        elif (day / "skipped.json").exists():
            add("BallSim 3D", "SKIPPED", "no 3D clip today, 2D only: " + json.loads((day / "skipped.json").read_text())["reason"],
                problem=False)
        elif (day / "ready.json").exists() and not json.loads((day / "ready.json").read_text()).get("late"):
            add("BallSim 3D", "ok", "today's clip is in the 06:00-08:00 window")
        elif (day / "ready.json").exists():
            add("BallSim 3D", "SKIPPED", "today's clip finished after the 04:40 queue (late), 2D only", problem=False)
        else:
            add("BallSim 3D", "unknown", "no clip and no skip note for today yet (the merge runs at 04:40)", problem=False)
    except Exception as e:
        add("BallSim 3D", "ERROR", f"{type(e).__name__}: {e}", problem=False)

# --- BallSim daily wind tunnel (BallSimPipeline/blender/tunnel_daily). Built a day ahead since 2026-11-15. A clip that
# fails on purpose writes failed.json (deadline, disk, framing...). Ten nights failed silently 11-05..11-15, so a
# failed.json written in the last 36 h is a problem here.
WT = Path("/Volumes/Extreme SSD/TikTokPipeline/BallSimPipeline/output/windtunnel/daily")
if ssd and WT.exists():
    try:
        fails, ready = [], []
        for k in range(-1, 3):
            d = WT / (now + dt.timedelta(days=k)).strftime("%Y-%m-%d")
            f = d / "failed.json"
            if f.exists() and now.timestamp() - f.stat().st_mtime < 36 * 3600:
                j = json.loads(f.read_text())
                fails.append(f"{d.name}: {j.get('stage')}: {'; '.join(j.get('problems') or [])}")
            if (d / "ready.json").exists():
                ready.append(d.name)
        if fails:
            add("BallSim tunnel", "FAILED", " | ".join(fails), key="ballsim-tunnel-failed", problem=True)
        elif ready:
            add("BallSim tunnel", "ok", "ready: " + ", ".join(ready))
        else:
            add("BallSim tunnel", "ok", "no clip ready yet, no failure in the last 36 h")
    except Exception as e:
        add("BallSim tunnel", "ERROR", f"{type(e).__name__}: {e}", problem=False)

# --- output watch (scripts/output-watch.py, every 4 h). It checks outputs at the public end (YouTube uploads, Bluesky
# posts, site builds, every job's exit) and pushes to ntfy. 2026-11-26..12-01 the daily how-to ran but never uploaded
# and nothing said so. Its problems show here too, and a report older than 12 h means the watcher itself stopped.
OW = HOME / ".purplelink" / "output-watch-report.json"
try:
    ow = json.loads(OW.read_text())
    ow_at = dt.datetime.fromisoformat(ow["checked"]).astimezone().replace(tzinfo=None)
    if age_h(ow_at) >= 12:
        add("output watch", "STALE", f"last run {ow_at:%b %d %H:%M}; is com.purplelink.output-watch loaded?",
            key="output-watch-stale")
    else:
        bad = [r for r in ow["rows"] if r["status"] in ("stale", "unchecked")]
        if not bad:
            add("output watch", "ok", f"{len(ow['rows'])} outputs checked {ow_at:%H:%M}")
        for r in bad:
            add(f"output {r['label']}", r["status"].upper(), r["detail"], key=f"output:{r['key']}")
except FileNotFoundError:
    add("output watch", "MISSING", f"{OW} not found; the output watch has never run", key="output-watch-missing")
except Exception as e:
    add("output watch", "ERROR", f"{type(e).__name__}: {e}")

# --- launchd
uid =subprocess.run(["id", "-u"], capture_output=True, text=True).stdout.strip()
for label, what in JOBS.items():
    out = subprocess.run(["launchctl", "print", f"gui/{uid}/{label}"], capture_output=True, text=True)
    if out.returncode != 0:
        add(f"job {what}", "NOT LOADED", label)
        continue
    code = next((l.split("=")[1].strip() for l in out.stdout.splitlines() if "last exit code" in l), "?")
    runs = next((l.split("=")[1].strip() for l in out.stdout.splitlines() if l.startswith("\truns =")), "?")
    if code in ("0", "(never exited)"):
        add(f"job {what}", "ok", f"last exit {code}, {runs} runs")
    else:
        add(f"job {what}", "FAILING", f"last exit {code}, {runs} runs", key=f"job:{label}:{code}")

# --- report
width = max(len(r[0]) for r in rows)
print(f"collector health, {now:%Y-%m-%d %H:%M}")
for area, status, detail in rows:
    print(f"  {area:<{width}}  {status:<9} {detail}")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps({"checked": now.isoformat(timespec="seconds"),
                           "problems": [m for _, m in problems],
                           "rows": [{"area": a, "status": s, "detail": d} for a, s, d in rows]}, indent=2))

# --- notify, once per problem per day
if "--notify" in sys.argv and problems:
    try:
        seen = json.loads(STATE.read_text())
    except Exception:
        seen = {}
    today = now.strftime("%Y-%m-%d")
    fresh = [(k, m) for k, m in problems if seen.get(k) != today]
    if fresh:
        def _short(k, m):
            # The sign-in problem's full text is a multi-line fix recipe; a banner cuts it off, so say the action.
            if k.startswith("photo-platforms:login:"):
                return "Sign in again to " + k.split(":", 2)[2].replace(",", ", ") + ": run python3 scripts/stats-collect.py --login"
            return m
        text = "; ".join(_short(k, m) for k, m in fresh)[:230].replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{text}" with title "Purplelink collectors need attention"'],
                       capture_output=True)
        for k, _ in fresh:
            seen[k] = today
        STATE.write_text(json.dumps(seen))
sys.exit(1 if problems else 0)
