#!/usr/bin/env python3
"""List every approved queue item that no session has been told about yet, for queue-auto-approve-dispatch step 1.

Why (2026-12-29): the dispatch routed pending items and re-listed only approved EMAILS, so a pr item approved from the
office page was never sent to anyone (q-20261229-104). Read-only on the queue.

An item is listed when it is in approved/, not expired, not done, its id is not in dispatch-routed.txt and its decision
note does not name the dispatch. One line per item, tab-separated: ACTION, id, kind, executor, job, file, target, note.

  SEND        email the dispatch sends itself
  ROUTE       hand to the owning session, after the already-built / already-live check
  BEN         needs_ben or spend: list for Ben, never route (needs_ben emails are left to unsent_approved.py)
  SUPERSEDED  another approved or done item says `replaces:` this one: never build it

Items from jobs that carry out their own approved items are left out, so nothing is posted twice.
Env for tests: PURPLELINK_QUEUE.
"""
import datetime
import json
import os
import re
from pathlib import Path

QUEUE = Path(os.environ.get("PURPLELINK_QUEUE") or Path.home() / ".purplelink" / "queue")

# These post or send their approved items themselves (see each task's SKILL.md).
OWN_JOBS = {"comments-replies-daily", "meta-business-inbox-daily", "meta-comment-drafts-daily",
            "meta-creator-dm-drafts-weekly", "weekly-studio-note", "newsletter-monthly", "newsletter-monthly-draft"}
MARK = "queue-auto-approve-dispatch"


def front(text):
    parts = text.split("---")
    fm = parts[1] if text.startswith("---") and len(parts) > 2 else ""
    # [ \t]*, not \s*: an empty value must not swallow the next line.
    return {k: v.strip().strip('"') for k, v in re.findall(r"^(\w+):[ \t]*(.*)$", fm, re.M)}


def logged_done(queue):
    out = set()
    log = queue / "log.jsonl"
    if log.exists():
        for line in log.read_text(errors="replace").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("action") == "done":
                out.add(d.get("id"))
    return out


def find(queue=None, today=None):
    queue = queue or QUEUE
    today = today or datetime.date.today().isoformat()
    routed_file = queue / "dispatch-routed.txt"
    routed = set(routed_file.read_text().split()) if routed_file.exists() else set()
    done = logged_done(queue)
    approved = [(p, p.read_text(errors="replace")) for p in sorted((queue / "approved").glob("*.md"))]
    replaced = {}
    # A replacement counts while it is still waiting for approval too: the same run may approve it.
    others = [p.read_text(errors="replace") for folder in ("done", "pending", "snoozed")
              for p in sorted((queue / folder).glob("*.md"))]
    for text in [t for _, t in approved] + others:
        fm = front(text)
        if fm.get("replaces"):
            replaced[fm["replaces"]] = fm.get("id", "?")
    rows, seen = [], set()
    for path, text in approved:
        fm = front(text)
        qid, kind = fm.get("id"), fm.get("kind", "")
        if not qid or qid in seen or qid in done or qid in routed:
            continue
        if fm.get("status") not in (None, "", "approved", "edited"):
            continue      # a stale pending copy must not hide the approved one
        seen.add(qid)
        if (fm.get("expires") or "9999")[:10] < today:
            continue
        if "## Decision note" in text and MARK in text.split("## Decision note")[-1]:
            continue
        needs_ben = fm.get("needs_ben", "").lower() in ("true", "yes", "1")
        note = f"replaces {fm['replaces']}" if fm.get("replaces") else ""
        if qid in replaced:
            action, note = "SUPERSEDED", f"by {replaced[qid]}"
        elif fm.get("job") in OWN_JOBS:
            continue
        elif needs_ben and kind == "email":
            continue
        elif needs_ben or kind == "spend":
            action = "BEN"
        elif kind == "email":
            action = "SEND"
        else:
            action = "ROUTE"
        rows.append({"action": action, "id": qid, "kind": kind, "executor": fm.get("executor", ""),
                     "job": fm.get("job", ""), "file": str(path), "target": fm.get("target", "")[:80], "note": note})
    return rows


def main():
    for r in find():
        print("\t".join(r[k] for k in ("action", "id", "kind", "executor", "job", "file", "target", "note")))


if __name__ == "__main__":
    main()
