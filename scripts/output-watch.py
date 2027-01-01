#!/usr/bin/env python3
"""Output watch: alarm when a company output goes quiet (2026-12-01).

Why: from 2026-11-26 the daily how-to job ran every day but could not upload (the upload browser lost the channel), and
the only signal was a fading macOS banner. collector-health.py checks inputs and exit codes; this checks outputs at the
public end: the newest upload in each YouTube channel's RSS feed, the newest company post on Bluesky, the site batch
build stamp, and every launchd job's last exit.

Each row is ok, stale (a problem), unchecked (the probe itself failed; never counted as ok), paused (paused on purpose)
or acked (a known problem muted until a date). Problems push to the phone through ntfy (the topic in
~/.config/purplelink/ntfy.env, else ~/.config/xarb/ntfy.env; never printed): once when first seen, then once a day as
"day N" while still red, then once when fixed. An unchecked row pushes only after 24 h.

Usage: output-watch.py [--no-push] [--json]
Files: registry output-watch-registry.json beside this script; report ~/.purplelink/output-watch-report.json; state
~/.purplelink/output-watch-state.json; acks ~/.purplelink/output-watch-ack.json ({"key": {"reason": "...",
"until": "YYYY-MM-DD"}}); kill switch ~/.purplelink/OUTPUT_WATCH_OFF (stops pushes, still writes the report).
Read-only toward every account: public feeds only, no tokens, no browser.
"""
from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import os
import re
import string
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HOME = Path.home()
PL = HOME / ".purplelink"
REGISTRY = Path(os.environ.get("OUTPUT_WATCH_REGISTRY", Path(__file__).with_name("output-watch-registry.json")))
REPORT = PL / "output-watch-report.json"
STATE = PL / "output-watch-state.json"
ACK = PL / "output-watch-ack.json"
OFF = PL / "OUTPUT_WATCH_OFF"
NTFY_CFG = [HOME / ".config/purplelink/ntfy.env", HOME / ".config/xarb/ntfy.env"]
# Private heartbeat topic read by .github/workflows/heartbeat.yml (off-machine check that this Mac is still running).
NTFY_HB = HOME / ".config/purplelink/heartbeat.env"
UNCHECKED_GRACE_H = 24
REPUSH_H = 20
UA = "Mozilla/5.0 (output-watch)"


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def parse_ts(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


RETRY_DELAYS = (10, 30)  # seconds before the 2nd and 3rd try


def transient(e: Exception) -> bool:
    """A failure worth another try: 5xx, 429, a timeout or a dropped connection. A 404 or 403 is a real answer."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code >= 500 or e.code == 429
    return isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError))


def http_get(url: str, delays=RETRY_DELAYS, sleep=time.sleep) -> bytes:
    """GET with a short backoff on transient failures. YouTube's RSS feeds answer 503 now and then, often to every
    channel in the same minute (six runs 2026-12-14..18 flagged all channels "unchecked" while every one was uploading)."""
    for i in range(len(delays) + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read()
        except Exception as e:
            if i == len(delays) or not transient(e):
                raise
            sleep(delays[i])


def row(c: dict, status: str, detail: str, age_h: float | None = None) -> dict:
    return {"key": c["key"], "label": c.get("label", c["key"]), "status": status, "detail": detail,
            "age_h": None if age_h is None else round(age_h, 1), "max_hours": c.get("max_hours")}


def by_age(c: dict, newest: dt.datetime, now: dt.datetime, what: str) -> dict:
    age = (now - newest).total_seconds() / 3600
    lim = c["max_hours"]
    st = "ok" if age <= lim else "stale"
    return row(c, st, f"last {what} {age / 24:.1f} days ago (normal gap up to {lim / 24:.1f} days)", age)


def check_youtube(c: dict, now: dt.datetime, fetch) -> dict:
    url = "https://www.youtube.com/feeds/videos.xml?channel_id=" + c["channel_id"]
    try:
        body = fetch(url)
    except Exception as e:
        # The same uploads, read through the channel's uploads playlist (UC... -> UU...): a second path when the
        # channel feed itself keeps failing.
        if not (c["channel_id"].startswith("UC") and transient(e)):
            raise
        body = fetch("https://www.youtube.com/feeds/videos.xml?playlist_id=UU" + c["channel_id"][2:])
    root = ET.fromstring(body)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    pubs = [parse_ts(e.findtext("a:published", default="", namespaces=ns))
            for e in root.findall("a:entry", ns) if e.findtext("a:published", default="", namespaces=ns)]
    if not pubs:
        return row(c, "stale", "the channel feed lists no uploads")
    return by_age(c, max(pubs), now, "upload")


def check_bluesky(c: dict, now: dt.datetime, fetch) -> dict:
    q = urllib.parse.urlencode({"actor": c["actor"], "limit": 20, "filter": "posts_no_replies"})
    d = json.loads(fetch("https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?" + q))
    own = [parse_ts(f["post"]["record"]["createdAt"]) for f in d.get("feed", []) if not f.get("reason")]
    if not own:
        return row(c, "stale", "no posts in the public feed")
    return by_age(c, max(own), now, "post")


def check_netlify_batch(c: dict, now: dt.datetime, fetch=None) -> dict:
    slot = Path(os.path.expanduser(c["slot_file"]))
    try:
        s = slot.read_text().strip()  # e.g. 2026-12-01-06, local time of the build slot
        t = dt.datetime.strptime(s, "%Y-%m-%d-%H").astimezone()
    except (OSError, ValueError) as e:
        return row(c, "unchecked", f"slot stamp unreadable ({type(e).__name__})")
    r = by_age(c, t, now, "build slot")
    if r["status"] != "ok":
        err = Path(os.path.expanduser(c.get("error_file", "/nonexistent")))
        tail = err.read_text(errors="replace").strip()[-160:] if err.exists() else ""
        if tail:
            r["detail"] += "; last error: " + " ".join(tail.split())
    return r


def check_file_age(c: dict, now: dt.datetime, fetch=None) -> dict:
    """A file a small local job rewrites on every pass: when it gets old, that job has stopped (its heartbeat)."""
    try:
        m = Path(os.path.expanduser(c["path"])).stat().st_mtime
    except OSError as e:
        return row(c, "stale", f"its file is missing or unreadable ({type(e).__name__})")
    return by_age(c, dt.datetime.fromtimestamp(m, dt.timezone.utc), now, "run")


BACKUP_SET = re.compile(r"^home-(full-essentials|delta)-(\d{4}-\d\d-\d\d)\.tar\.gz(?:\.p([a-z]{3}))?$")
SF_DATALESS = 0x40000000   # the file's content is only in the cloud: it was uploaded, then freed from this Mac
UPLOADED_SWIFT = """import Foundation
for p in CommandLine.arguments.dropFirst() {
  let v = try? URL(fileURLWithPath: p).resourceValues(forKeys: [.ubiquitousItemIsUploadedKey])
  print(v?.ubiquitousItemIsUploaded == true ? "yes" : "no")
}"""


def in_cloud(paths: list[Path]) -> bool:
    """True when every file really reached the cloud; being in the sync folder is not enough."""
    local = [str(p) for p in paths if not getattr(p.stat(), "st_flags", 0) & SF_DATALESS]
    if not local:
        return True
    r = subprocess.run(["/usr/bin/swift", "-e", UPLOADED_SWIFT, *local], capture_output=True, text=True, timeout=120)
    return r.stdout.split() == ["yes"] * len(local)


def whole_set(parts: dict[str, Path]) -> bool:
    """One plain file, or parts aaa, aab, ... with none missing. Every part but the last has the same size,
    and the backup job never leaves a set of one part: a lone .paaa is an upload that stopped."""
    if "" in parts:
        return parts[""].stat().st_size > 0
    names = sorted(parts)
    want = ["".join(x) for x in itertools.islice(itertools.product(string.ascii_lowercase, repeat=3), len(names))]
    sizes = [parts[n].stat().st_size for n in names]
    return len(names) > 1 and names == want and len(set(sizes[:-1])) == 1 and 0 < sizes[-1] < sizes[0]


def newest_offsite(folder: Path, uploaded=in_cloud) -> str | None:
    """Date of the newest night this folder can restore: a complete full, or a complete delta after one."""
    sets: dict[tuple[str, str], dict[str, Path]] = {}
    for p in folder.iterdir():
        m = BACKUP_SET.match(p.name)
        if m:
            sets.setdefault((m[2], m[1]), {})[m[3] or ""] = p
    good = lambda k: whole_set(sets[k]) and uploaded(list(sets[k].values()))
    full = next((d for d, kind in sorted(sets, reverse=True) if kind == "full-essentials" and good((d, kind))), None)
    if full is None:
        return None
    return next((d for d, kind in sorted(sets, reverse=True) if kind == "delta" and d > full and good((d, kind))), full)


def check_cloud_backup(c: dict, now: dt.datetime, fetch=None, uploaded=in_cloud) -> dict:
    """The off-site home backup, read from the cloud folders themselves and never from the backup job's own word.
    From 2026-12-13 to 12-25 the job skipped the essential files every night and still logged "backup done"."""
    best, errors = None, []
    for f in c["folders"]:
        try:
            d = newest_offsite(Path(os.path.expanduser(f)), uploaded)
        except (OSError, subprocess.SubprocessError) as e:
            errors.append(type(e).__name__)
            continue
        best = max(filter(None, (best, d)), default=None)
    if best is None:
        if errors:
            return row(c, "unchecked", f"cloud folder unreadable ({', '.join(errors)})")
        return row(c, "stale", "no complete off-site copy of the essential files")
    r = by_age(c, dt.datetime.strptime(best + " 03", "%Y-%m-%d %H").astimezone(), now, "complete off-site copy")
    if r["status"] != "ok" and errors:
        r["detail"] += f"; one cloud folder was unreadable ({', '.join(errors)})"
    return r


def launchctl_list() -> str:
    return subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=30).stdout


def job_block_reason(label: str, agents_dir: Path | None = None, lines: int = 60) -> str:
    """The job's own explanation for its last failure, if it printed one.

    Jobs that stop on purpose print a line with "BLOCK:" (rf-daily: "BLOCK: no meta-page.json; Ben runs
    video/rf-daily/meta_install.py once"). "last run exited 2" alone sent people to read the log; this puts the
    reason in the row. Reads the last `lines` lines of the log named in the job's plist; empty when there is none.
    """
    import plistlib
    plist = (agents_dir or HOME / "Library/LaunchAgents") / f"{label}.plist"
    try:
        info = plistlib.loads(plist.read_bytes())
        log = Path(info.get("StandardErrorPath") or info.get("StandardOutPath") or "")
        if not log.name or not log.exists():
            return ""
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 65536))
            tail = f.read().decode("utf-8", "replace").splitlines()[-lines:]
    except (OSError, ValueError, plistlib.InvalidFileException):
        return ""
    hits = [ln for ln in tail if "BLOCK:" in ln]
    if not hits:
        return ""
    reason = hits[-1][hits[-1].index("BLOCK:"):].replace(str(HOME), "~")
    return " ".join(reason.split())[:200]


def start_failure(path: str | None) -> str:
    """Why the on-demand server's latest start failed, from its proxy log; '' when it came up or nothing is known."""
    if not path:
        return ""
    try:
        with Path(path).expanduser().open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    bad, first = 0, ""
    for ln in reversed(lines):
        if "not answering after" in ln:
            bad, first = bad + 1, ln[:16]
        elif " answering after " in ln:
            break
    return f"last {bad} start(s) failed, since {first}" if bad else ""


def check_launchd(c: dict, now: dt.datetime, fetch=None, listing=None, agents_dir: Path | None = None) -> list[dict]:
    text = launchctl_list() if listing is None else listing
    ok_codes = c.get("ok_codes", {})
    rows, n = [], 0
    for line in text.splitlines()[1:]:
        parts = line.split(None, 2)
        if len(parts) != 3 or not parts[2].startswith(tuple(c["prefixes"])):
            continue
        pid, code, label = parts
        n += 1
        failed = start_failure(c.get("start_logs", {}).get(label))
        if failed:      # the proxy kills a failed start with SIGTERM, the same exit code as a normal idle stop
            sub = {"key": "launchd:" + label, "label": "Job " + label, "max_hours": None}
            rows.append(row(sub, "stale", failed))
            continue
        if pid != "-" or code == "0" or int(code) in ok_codes.get(label, []):
            continue  # running now (a past exit is history) or clean
        sub = {"key": "launchd:" + label, "label": "Job " + label, "max_hours": None}
        why = job_block_reason(label, agents_dir)
        rows.append(row(sub, "stale", f"last run exited {code}" + (f"; {why}" if why else "")))
    if not n:
        rows.append(row(c, "unchecked", "launchctl listed no matching jobs"))
    return rows


CHECKS = {"youtube": check_youtube, "bluesky": check_bluesky, "netlify_batch": check_netlify_batch,
          "launchd": check_launchd, "file_age": check_file_age, "cloud_backup": check_cloud_backup}


def run_checks(reg: dict, now: dt.datetime, fetch=http_get, listing=None) -> list[dict]:
    rows = []
    for c in reg["checks"]:
        pause = c.get("paused_if")
        if pause and Path(os.path.expanduser(pause)).exists():
            rows.append(row(c, "paused", f"paused on purpose ({pause} exists)"))
            continue
        try:
            if c["kind"] == "launchd":
                rows.extend(check_launchd(c, now, fetch, listing))
            else:
                rows.append(CHECKS[c["kind"]](c, now, fetch))
        except Exception as e:  # a broken probe is a finding, never a silent ok
            rows.append(row(c, "unchecked", f"check failed: {type(e).__name__}: {str(e)[:120]}"))
    return rows


def apply_acks(rows: list[dict], acks: dict, now: dt.datetime) -> None:
    today = now.astimezone().date().isoformat()
    for r in rows:
        a = acks.get(r["key"])
        if r["status"] in ("stale", "unchecked") and a and str(a.get("until", "")) >= today:
            r["status"] = "acked"
            r["detail"] += f" [muted until {a['until']}: {a.get('reason', '')}]"


def plan_pushes(rows: list[dict], state: dict, now: dt.datetime) -> tuple[list[str], list[str], dict]:
    """Return (alarm lines, fixed lines, new state). Pure: no I/O."""
    new_state, alarms, fixed = {}, [], []
    seen = set()
    for r in rows:
        k = r["key"]
        seen.add(k)
        if r["status"] not in ("stale", "unchecked"):
            if k in state and state[k].get("pushed"):
                fixed.append(f"{r['label']}: back to normal")
            continue
        s = dict(state.get(k) or {"first": now.isoformat()})
        first = parse_ts(s["first"])
        held_h = (now - first).total_seconds() / 3600
        last = parse_ts(s["pushed"]) if s.get("pushed") else None
        due = r["status"] == "stale" or held_h >= UNCHECKED_GRACE_H
        if due and (last is None or (now - last).total_seconds() / 3600 >= REPUSH_H):
            day = round(held_h / 24) + 1  # repush at ~20 h reads "day 2", not "day 1"
            tag = "new" if last is None else f"day {day}"
            alarms.append(f"{r['label']}: {r['detail']} ({tag})")
            s["pushed"] = now.isoformat()
        new_state[k] = s
    for k, s in state.items():  # a key that vanished (job unloaded) counts as cleared
        if k not in seen and s.get("pushed"):
            fixed.append(f"{k}: no longer reported")
    return alarms, fixed, new_state


def failing(rows: list[dict], state: dict, now: dt.datetime) -> list[dict]:
    """The rows that make this run exit 1: the same rule as a push. A probe that failed is a problem only once it has
    failed for UNCHECKED_GRACE_H (2027-01-01: YouTube answered 503 for five channels, and the exit code alone sent a
    "Needs you" email at 02:40)."""
    def old(r):
        first = (state.get(r["key"]) or {}).get("first")
        return bool(first) and (now - parse_ts(first)).total_seconds() / 3600 >= UNCHECKED_GRACE_H
    return [r for r in rows if r["status"] == "stale" or (r["status"] == "unchecked" and old(r))]


def ntfy_cfg() -> tuple[str, str] | None:
    for p in NTFY_CFG:
        if p.exists():
            d = dict(l.split("=", 1) for l in p.read_text().splitlines() if "=" in l and not l.startswith("#"))
            if d.get("NTFY_TOPIC"):
                return d.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/"), d["NTFY_TOPIC"].strip()
    return None


def push(title: str, body: str, priority: str) -> bool:
    cfg = ntfy_cfg()
    if not cfg:
        return False
    server, topic = cfg
    req = urllib.request.Request(f"{server}/{topic}", data=body.encode(), method="POST",
                                 headers={"Title": title, "Priority": priority, "Tags": "warning"})
    try:
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except Exception:
        return False


def heartbeat(now: dt.datetime) -> bool:
    """Tell the off-machine checker this Mac and the watch are alive. Never raises."""
    try:
        d = dict(l.split("=", 1) for l in NTFY_HB.read_text().splitlines() if "=" in l and not l.startswith("#"))
        topic = d["NTFY_HEARTBEAT_TOPIC"].strip()
        server = d.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        req = urllib.request.Request(f"{server}/{topic}", data=f"hb {now.isoformat()}".encode(), method="POST")
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except Exception:
        return False


def banner(title: str, body: str) -> None:
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(["osascript", "-e", f'display notification "{esc(body[:200])}" with title "{esc(title)}"'],
                   capture_output=True, timeout=15)


def load(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true", help="report only; do not push or change alert state")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    now = utcnow()
    if not a.no_push:
        heartbeat(now)  # first, so a crash in the checks below still counts as "Mac alive"
    rows = run_checks(json.loads(REGISTRY.read_text()), now)
    apply_acks(rows, load(ACK, {}), now)
    problems = [r for r in rows if r["status"] in ("stale", "unchecked")]
    # The kill switch stops the state file too, so without it there is no age to go by: count every problem.
    bad = problems if OFF.exists() else failing(rows, load(STATE, {}), now)
    pushed = None
    if not a.no_push and not OFF.exists():
        alarms, fixed, new_state = plan_pushes(rows, load(STATE, {}), now)
        if alarms or fixed:
            n = len(problems)
            title = f"Purplelink: {n} output{'s' if n != 1 else ''} need attention" if alarms else "Purplelink: fixed"
            body = "\n".join(alarms + fixed)
            prio = "high" if any("(day" in x for x in alarms) else "default"
            pushed = push(title, body, prio)
            if not pushed:
                banner(title, body)  # fallback so a missing topic is not silent
            if pushed or not alarms:
                STATE.write_text(json.dumps(new_state, indent=1))
        else:
            STATE.write_text(json.dumps(new_state, indent=1))
    REPORT.write_text(json.dumps({"checked": now.isoformat(), "problems": len(problems), "pushed": pushed,
                                  "rows": rows}, indent=1))
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(f"{r['status']:9} {r['label']:42} {r['detail']}")
        print(f"{len(problems)} problem(s); report {REPORT}")
    return 1 if bad else 0


def guarded_main() -> int:
    """A crash (bad registry edit, bug) must not be silent: push it and exit 3, which launchd shows as a failure."""
    try:
        return main()
    except SystemExit:
        raise
    except Exception as e:
        msg = f"{type(e).__name__}: {str(e)[:200]}"
        print("output watch crashed: " + msg, file=sys.stderr)
        if not push("Purplelink: output watch crashed", msg, "high"):
            banner("Purplelink: output watch crashed", msg)
        return 3


if __name__ == "__main__":
    sys.exit(guarded_main())
