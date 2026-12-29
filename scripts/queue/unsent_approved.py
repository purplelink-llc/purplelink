#!/usr/bin/env python3
"""List approved approval-queue emails that nobody has sent, and write one paste-ready brief per owner group.

Why (2026-12-18): an email that Ben approves from the office page goes to ~/.purplelink/queue/approved/ and stays there.
The daily dispatch (queue-auto-approve-dispatch) only looks at PENDING items and skips needs_ben:true, so nothing routes
them to a session that can use Mail. Six Dana emails sat for three days and 18 more still sit. This script is the
detector: read-only on the queue, it never sends, approves, rejects or moves anything.

An approved email counts as unsent when its id has no `done` entry in log.jsonl AND its recipient address is not in
hub/outreach/send-log.csv. Items listed in the skip file (default ~/.purplelink/queue/unsent-skip.txt, one id per line,
`#` comments) or given with --skip are left out (for example an item Ben dropped).

Usage:
  unsent_approved.py                      table of unsent approved emails, exit 1 if there are any
  unsent_approved.py --briefs [--out DIR] also write DIR/<group>.md, a paste-ready brief per owner group
  unsent_approved.py --json               machine-readable list
  unsent_approved.py --needs-ben          only needs_ben items, as finished lines for the dispatch reply (always exit 0)
  unsent_approved.py --older-than-hours N only items approved at least N hours ago (default 0)
Env for tests: PURPLELINK_QUEUE, PURPLELINK_SEND_LOG.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
QUEUE = Path(os.environ.get("PURPLELINK_QUEUE") or HOME / ".purplelink" / "queue")
SEND_LOG = Path(os.environ.get("PURPLELINK_SEND_LOG") or HOME / ".purplelink" / "hub" / "outreach" / "send-log.csv")

# job (or id) pattern -> owner group. First match wins; anything else is "other".
GROUPS = [
    (r"company-outreach-email-weekly|-lib\d", "library-press"),
    (r"rubblefront|-rf\d", "rubblefront"),
    (r"newsletter", "newsletter"),
    (r"dana-local-business", "dana-local-business"),
    (r"gap-analysis", "gap-outreach"),
]

HEAD = """Approved queue emails that were never sent (found by scripts/queue/unsent_approved.py, {when}).
They were approved from the office page, but the daily dispatch skips needs_ben:true items and does not route items that were approved before it ran, so no session was told. None has a `done` entry in the queue log or a row in hub/outreach/send-log.csv.

STEP 1 (read-only): for each item below read the file in full, then check Mail Sent (sqlite3 -readonly on a copy of ~/Library/Mail/V10/MailData/Envelope Index; osascript may be denied) and your own notes. Make a list: sent / not sent.
STEP 2: for each item NOT sent: re-check prices, versions and links (and utm_content) against site/llms.txt and the live target; run python3 scripts/queue/outreach_guard.py rows and lint --first-touch on the draft. If anything fails, do not send; say why. Otherwise send from Mail as "Ben from Purplelink LLC <ben@purplelink.llc>" (one send each, poll Sent, no duplicates), then approval_queue.py done <id> --url <what you have> and add the row to hub/outreach/send-log.csv. Where an item has executor ben, Ben sends by hand: give him a paste-ready pack and the done command instead.
HARD LIMITS: only the items listed; nothing to Georgia State people; no new accounts, CAPTCHAs or passwords; never approve or reject queue items; Reddit is manual; no X, no replies. Report to Ben at the end: sent / not sent / held and why.
"""


def front(path):
    text = path.read_text(errors="replace")
    parts = text.split("---")
    fm = parts[1] if text.startswith("---") and len(parts) > 2 else ""
    get = lambda k: (re.search(r"^" + k + r":\s*(.*)$", fm, re.M) or [None, ""])[1].strip().strip('"')
    return {k: get(k) for k in ("id", "job", "kind", "target", "executor", "needs_ben", "status", "created", "expires")}


def group_of(item):
    key = f"{item['job']} {item['id']}"
    for pat, name in GROUPS:
        if re.search(pat, key):
            return name
    return "other"


def done_ids(queue):
    out = {}
    log = queue / "log.jsonl"
    if log.exists():
        for line in log.read_text(errors="replace").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("action") == "done":
                out[d["id"]] = d.get("ts")
    return out


def approved_ts(queue):
    out = {}
    log = queue / "log.jsonl"
    if log.exists():
        for line in log.read_text(errors="replace").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("action") == "approved":
                out[d["id"]] = d.get("ts")
    return out


def skips(queue, extra):
    ids = set(extra or [])
    f = queue / "unsent-skip.txt"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.split("#")[0].strip()
            if line:
                ids.add(line)
    return ids


def find_unsent(queue=None, send_log=None, skip=(), older_than_hours=0, now=None):
    queue = queue or QUEUE            # looked up per call so tests can point the module at a throwaway queue
    send_log = send_log or SEND_LOG
    now = now or datetime.now(timezone.utc)
    sent_text = send_log.read_text(errors="replace").lower() if send_log.exists() else ""
    done = done_ids(queue)
    appr = approved_ts(queue)
    seen, rows = set(), []
    for p in sorted((queue / "approved").glob("*email*.md")):
        it = front(p)
        if not it["id"] or it["id"] in seen or it["id"] in skip or it["id"] in done:
            continue
        if it["status"] not in ("", "approved", "edited"):      # edited: approved, then reworded
            continue      # a stale duplicate copy of an item that is still pending, for example
        seen.add(it["id"])
        em = re.search(r"[\w.+-]+@[\w.-]+\.\w+", it["target"])
        if em and em.group(0).lower() in sent_text:
            continue
        hours = None
        if appr.get(it["id"]):
            try:
                hours = (now - datetime.fromisoformat(appr[it["id"]])).total_seconds() / 3600
            except ValueError:
                pass
        if older_than_hours and (hours is None or hours < older_than_hours):
            continue
        it.update(group=group_of(it), file=str(p), approved_hours_ago=None if hours is None else round(hours))
        rows.append(it)
    return rows


def warning(row, today):
    """Why a listed item must not simply be sent, or "" when nothing in it says so."""
    text = Path(row["file"]).read_text(errors="replace")
    if row["target"].startswith("DRY RUN"):
        return "DRY RUN, never send"
    if re.search(r"\bHOLD\b[^\n]*(do not send|not before|stands|still applies)", text):
        return "ON HOLD, do not send yet (read the file)"
    if row["expires"] and row["expires"][:10] < today:
        return f"EXPIRED {row['expires'][:10]}, check before sending"
    return ""


def needs_ben_lines(rows, today):
    mine = [r for r in rows if r["needs_ben"].lower() in ("true", "yes", "1")]
    if not mine:
        return []
    out = [f"Approved, needs you, not sent: {len(mine)}"]
    for r in mine:
        note = warning(r, today)
        out.append(f"- {r['id']} | {r['executor']} | {r['target'][:60]} | {r['file']}" + (f" | {note}" if note else ""))
    return out


def write_briefs(rows, out_dir, when):
    out_dir.mkdir(parents=True, exist_ok=True)
    by = {}
    for r in rows:
        by.setdefault(r["group"], []).append(r)
    paths = []
    for g, items in sorted(by.items()):
        lines = [f"# Brief: {g} emails (paste into a Mail-capable session)\n", HEAD.format(when=when), "\nITEMS:"]
        for r in items:
            tag = "executor ben" if r["executor"] == "ben" else f"executor {r['executor']}"
            nb = ", needs_ben" if r["needs_ben"] == "true" else ""
            lines.append(f"- {r['id']} ({tag}{nb}): {r['target'][:100]}\n  file: {r['file']}")
        p = out_dir / f"{g}.md"
        p.write_text("\n".join(lines) + "\n")
        paths.append(p)
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--briefs", action="store_true")
    ap.add_argument("--out", default=str(QUEUE / "unsent-briefs"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--needs-ben", action="store_true")
    ap.add_argument("--skip", action="append", default=[])
    ap.add_argument("--older-than-hours", type=float, default=0)
    a = ap.parse_args(argv)
    rows = find_unsent(skip=skips(QUEUE, a.skip), older_than_hours=a.older_than_hours)
    when = datetime.now().strftime("%Y-%m-%d %H:%M")
    if a.needs_ben:
        for line in needs_ben_lines(rows, datetime.now().strftime("%Y-%m-%d")):
            print(line)
        return 0
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(f"{r['group']:<20} {r['id']:<18} {r['executor']:<12} nb={r['needs_ben'] or '-':<5} "
                  f"{r['approved_hours_ago'] if r['approved_hours_ago'] is not None else '?':>5}h  {r['target'][:60]}")
        print(f"{len(rows)} approved email(s) with no done entry and no send-log row")
    if a.briefs and rows:
        for p in write_briefs(rows, Path(a.out), when):
            print("wrote", p)
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
