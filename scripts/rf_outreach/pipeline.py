"""ingest, filter, score, draft, then either write drafts to the drafts folder (dry run) or queue them (--queue)."""
import collections
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config, draft, enrich, filters, guard, parse, store


# ---------------------------------------------------------------- ingest
def ingest(db, mdir: Path = None) -> dict:
    mdir = mdir or config.marketing_dir()
    n = {"creators": 0, "suppressions": 0}
    texts = {}
    for f in ("creators.md", "creators-mobile.md", "press.md", "curators.md", "communities.md"):
        p = mdir / f
        texts[f] = p.read_text(encoding="utf-8") if p.exists() else ""
    for f in ("creators.md", "creators-mobile.md"):
        if not texts[f]:
            continue
        for r in parse.parse_creator_rows(texts[f], f) + parse.parse_extra_leads(texts[f], f):
            store.upsert_creator(db, r)
            n["creators"] += 1
        for name, handle in parse.parse_do_not_pitch(texts[f]):
            store.add_suppression(db, "name", name, "published no-AI policy (do-not-pitch table)", f)
            store.add_suppression(db, "handle", handle, "published no-AI policy (do-not-pitch table)", f)
            n["suppressions"] += 1
    for kind, val, src in parse.parse_prose_suppressions(texts["press.md"], texts["curators.md"], texts["communities.md"]):
        store.add_suppression(db, kind, val, "stated no-AI position or AI-flag list", src)
        n["suppressions"] += 1
    # Anyone who replied "no" or any reply at all is never written to again.
    for r in db.execute("SELECT c.name, c.handle FROM reply r JOIN creator c ON c.id=r.creator_id"):
        store.add_suppression(db, "handle", r["handle"], "replied; stop after any reply", "reply")
    # The owner's own no-contact list (names, emails or @domains, one per line), kept outside the repo.
    nc = config.state_dir() / "no_contact.txt"
    if nc.exists():
        for line in nc.read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            kind = "domain" if line.startswith("@") else "email" if "@" in line else "name"
            store.add_suppression(db, kind, line.lstrip("@"), "owner no-contact list", "no_contact.txt")
    db.commit()
    return n


# ---------------------------------------------------------------- selection
def evaluate(db, today: dt.date, assume_list_activity: bool) -> dict:
    """Run every filter on every creator. Returns {'kept': [...], 'dropped': {id: [(code, why)]}, 'rows': [creator rows]}."""
    creators = db.execute("SELECT * FROM creator ORDER BY id").fetchall()
    dropped, passing = {}, []
    for c in creators:
        why = filters.static_reasons(db, c, today, assume_list_activity, store)
        if why:
            dropped[c["id"]] = why
        else:
            passing.append(c)
    # Guard: known people, IS/Georgia State text, suppression list by address.
    if passing:
        rows = [{"name": c["name"], "email": c["contact_route"] if c["contact_kind"] == "email" else "",
                 "notes": (c["raw_row"] or "")[:1500], "institution": ""} for c in passing]
        flagged = guard.check_rows(rows)
        keep = []
        for i, c in enumerate(passing):
            if i in flagged:
                dropped[c["id"]] = [("guard", f"{flagged[i][0]}: {flagged[i][1]}")]
            else:
                keep.append(c)
        passing = keep
    # Rows that already have a real message are done.
    done = {r[0] for r in db.execute("SELECT creator_id FROM message WHERE kind='first' AND status IN ('queued','sent')")}
    passing = [c for c in passing if c["id"] not in done]
    return {"passing": passing, "dropped": dropped, "total": len(creators)}


def build_drafts(db, passing, today, assume_list_activity, settings, limit) -> tuple:
    """Score and draft. Returns (drafts, extra_drops) where drafts are dicts sorted by fit score."""
    scored, extra_off = [], {}
    for c in passing:
        sig = db.execute("SELECT * FROM signal WHERE creator_id=?", (c["id"],)).fetchall()
        if c["last_active_src"] == "api":   # verified rows draft from current API titles only, never from the stale list
            sig = [s for s in sig if s["source"].endswith("-api")]
        if filters.off_genre(c, sig):
            extra_off[c["id"]] = [("off_genre", "latest uploads are not about tactics, strategy or roguelikes")]
            continue
        scored.append((filters.fit_score(c, sig), c, sig))
    scored.sort(key=lambda t: (-t[0], t[1]["handle"].lower()))
    out, extra = [], dict(extra_off)
    for score, c, sig in scored:
        if len(out) >= limit:
            break
        # One recorded Twitch stream of a tactics game is enough evidence for a discovered streamer (the email names
        # that game); list rows and YouTube still need two dated facts.
        need = 1 if c["list_kind"] == "twitch-discovered" else 2
        facts = draft.pick_facts([dict(s) for s in sig], min_facts=need)
        if len(facts) < need or (need == 1 and not draft.pick_game([dict(s) for s in sig])):
            extra[c["id"]] = [("too_few_facts", "not enough checkable facts")]
            continue
        content = draft.utm_content(c["handle"])
        subject, body = draft.first_touch(c["name"], facts, content, settings, game=draft.pick_game([dict(s) for s in sig]))
        probs = draft.own_checks(body, subject=subject)
        if not probs:
            probs = draft.guard_check(subject, body)
        if probs:
            extra[c["id"]] = [("guard", "draft failed: " + "; ".join(probs)[:200])]
            continue
        _, _, act = filters.activity(c, today, assume_list_activity)
        out.append({"creator": c, "score": score, "facts": facts, "subject": subject, "body": body,
                    "utm_content": content, "activity": act})
    return out, extra


# ---------------------------------------------------------------- output
def draft_file_text(d) -> str:
    c = d["creator"]
    route = c["contact_route"] if c["contact_kind"] == "email" else f"contact form {c['contact_route']}"
    head = [
        "---",
        f"recipient: @{c['handle']} ({c['platform']})",
        f"route: {c['contact_kind']}",
        f"to: {route}",
        f"subject: {d['subject']}",
        f"utm_content: {d['utm_content']}",
        f"fit_score: {d['score']}",
        f"activity: {d['activity']}",
        "guard: pass (rows and lint; the two allowed links masked, see the cli.py docstring)",
        "status: DRY RUN, not queued, not sent",
        "---", "",
    ]
    ev = ["", "---", "Evidence (the two facts and where each comes from)"]
    for sentence, src in d["facts"]:
        ev.append(f"- {sentence} Source: {src}")
    return "\n".join(head) + d["body"] + "\n".join(ev) + "\n"


def write_drafts(drafts: list, today: dt.date) -> list:
    """Replace the drafts this job wrote earlier (tracked in manifest.json), write the new ones, return paths."""
    ddir = config.ensure_state() / "drafts"
    man = ddir / "manifest.json"
    if man.exists():
        for name in json.loads(man.read_text()).get("files", []):
            f = ddir / name
            if f.parent == ddir and f.suffix == ".md" and f.exists():
                f.unlink()
    names = []
    for i, d in enumerate(drafts, 1):
        name = f"{today.isoformat()}-{i:02d}-{draft.slug(d['creator']['handle'])}.md"
        (ddir / name).write_text(draft_file_text(d), encoding="utf-8")
        names.append(name)
    man.write_text(json.dumps({"written": today.isoformat(), "files": names}))
    return names


def queue_item_text(d, today: dt.date) -> str:
    c = d["creator"]
    exp = (today + dt.timedelta(days=7)).isoformat()
    facts = "\n".join(f"- {s} Source: {src}" for s, src in d["facts"])
    return (
        "---\n"
        f"job: rf-outreach\nmodel: none\nkind: email\ntarget: \"creator email: {c['platform']} @{c['handle']}\"\n"
        "executor: ben\nrisk: low\neffort_minutes: 2\n"
        f"expires: {exp}\nexpected_effect: \"0 to 1 replies per 10 emails (estimate, brief section 2)\"\n"
        "ledger: rubblefront-outreach\nneeds_ben: true\n---\n"
        f"## Ask\nSend this first-touch email to a creator at their published contact route ({c['contact_kind']}).\n\n"
        f"## Why now\n- Early Access is being set for January 2027; the free demo is live (brief section 3, week 3).\n"
        f"- Fit score {d['score']}; {d['activity']}.\n\n"
        f"## Draft\n```\nSubject: {d['subject']}\n\n{d['body']}```\n\n"
        f"## Verify\n{facts}\n- Guard: outreach_guard rows and lint passed; links checked in scripts/rf_outreach/draft.py.\n\n"
        "## If approved\nSend one message from Mail.app as 'Ben from Purplelink LLC', confirm in Sent, then record it with "
        "`cli.py mark-sent`.\n\n## If rejected\nGive a reason code.\n\n## Evidence\nnone\n"
    )


def queue_offline() -> bool:
    """RF_QUEUE_OFFLINE=1 skips the queue lint's URL resolution (tests). A real --queue leaves it off."""
    return os.environ.get("RF_QUEUE_OFFLINE") == "1"


def queue_lint_offline(d, today) -> list:
    """Run the queue's own lint on a draft against an empty temporary queue (read-only, offline). Returns problems."""
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "item.md"
        f.write_text(queue_item_text(d, today).replace("---\n", f"---\nid: q-test-1\ncreated: {today.isoformat()}\nstatus: pending\n", 1), encoding="utf-8")
        env = dict(os.environ, PURPLELINK_QUEUE=str(Path(td) / "q"))
        p = subprocess.run([sys.executable, str(config.queue_script()), "lint", str(f), "--offline"], capture_output=True, text=True, env=env, timeout=60)
    if p.returncode == 0:
        return []
    return [l.strip("- ").strip() for l in p.stdout.splitlines() if l.startswith("  -")] or [p.stdout[:150] + p.stderr[:150]]


def queue_drafts(db, drafts, today) -> list:
    out = []
    now = dt.datetime.combine(today, dt.datetime.now().time()).isoformat(timespec="seconds")   # stamped with the run day, which the caps count by
    for d in drafts:
        c = d["creator"]
        text = queue_item_text(d, today)
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "item.md"
            f.write_text(text, encoding="utf-8")
            p = subprocess.run([sys.executable, str(config.queue_script()), "new", str(f)] + (["--offline"] if queue_offline() else []),
                               capture_output=True, text=True, timeout=120)
        m = re.search(r"(q-[\w\-]+) -> (\w[\w\-]*)", p.stdout)
        if not m or m.group(2) != "pending":
            out.append((c["handle"], "queue refused: " + (p.stdout + p.stderr)[:200]))
            continue
        db.execute("INSERT INTO message(creator_id, kind, subject, body, status, utm_content, guard_result, created_at, queued_at, queue_id) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (c["id"], "first", d["subject"], d["body"], "queued", d["utm_content"], "pass", now, now, m.group(1)))
        db.commit()
        out.append((c["handle"], m.group(1)))
    return out


# ---------------------------------------------------------------- follow-ups
def due_followups(db, today: dt.date) -> list:
    rows = db.execute(
        "SELECT m.id, m.creator_id, m.subject, m.utm_content, s.sent_at FROM message m JOIN send s ON s.message_id=m.id "
        "WHERE m.kind='first' AND m.status='sent'").fetchall()
    out = []
    for r in rows:
        if (today - dt.date.fromisoformat(r["sent_at"][:10])).days < config.FOLLOWUP_DAYS:
            continue
        if db.execute("SELECT 1 FROM reply WHERE creator_id=?", (r["creator_id"],)).fetchone():
            continue
        if db.execute("SELECT 1 FROM message WHERE creator_id=? AND kind='followup'", (r["creator_id"],)).fetchone():
            continue
        out.append(r)
    return out


# ---------------------------------------------------------------- bookkeeping (no sending)
def mark_sent(db, message_id: int, today: dt.date, note: str = "") -> None:
    db.execute("INSERT INTO send(message_id, sent_at, note) VALUES(?,?,?)", (message_id, today.isoformat(), note))
    db.execute("UPDATE message SET status='sent' WHERE id=?", (message_id,))
    db.commit()


def mark_reply(db, handle: str, kind: str, today: dt.date, note: str = "") -> None:
    c = db.execute("SELECT id FROM creator WHERE lower(handle)=?", (handle.lstrip("@").lower(),)).fetchone()
    if not c:
        raise SystemExit(f"unknown handle {handle}")
    db.execute("INSERT INTO reply(creator_id, received_at, kind, note) VALUES(?,?,?,?)", (c["id"], today.isoformat(), kind, note))
    store.add_suppression(db, "handle", handle.lstrip("@"), f"replied ({kind}): stop after any reply", "reply")
    db.commit()


# ---------------------------------------------------------------- the run
def run(db, today: dt.date, queue: bool, assume_list_activity: bool, limit: int = None, settings=None) -> dict:
    settings = settings or config.settings()
    if queue and assume_list_activity:
        raise SystemExit("--assume-list-activity is for the dry run only and cannot be combined with --queue")
    ev = evaluate(db, today, assume_list_activity)
    day_used, week_used = store.counts_for_caps(db, today) if queue else (0, 0)
    room = max(0, min(config.DAY_CAP - day_used, config.WEEK_CAP - week_used))
    limit = min(limit, room) if limit is not None else room
    drafts, extra = build_drafts(db, ev["passing"], today, assume_list_activity, settings, limit)
    dropped = dict(ev["dropped"])
    dropped.update(extra)
    result = {"today": today.isoformat(), "mode": "queue" if queue else "dry-run", "total": ev["total"],
              "passed_filters": len(ev["passing"]), "drafts": len(drafts), "caps": {"day_used": day_used, "week_used": week_used, "room": room},
              "first_reason": dict(collections.Counter(w[0][0] for w in dropped.values())),
              "any_reason": dict(collections.Counter(code for w in dropped.values() for code, _ in w))}
    if queue:
        result["queued"] = queue_drafts(db, drafts, today)
        result["followups_due"] = len(due_followups(db, today))
    else:
        problems = []
        for d in drafts:
            problems += [(d["creator"]["handle"], p) for p in queue_lint_offline(d, today)]
        result["queue_lint_problems"] = problems
        if drafts:
            result["files"] = write_drafts(drafts, today)
        else:   # an empty run must not wipe the previous drafts
            result["files"] = []
            result["note"] = "no drafts this run; previous drafts kept"
        result["followups_due"] = len(due_followups(db, today))
    names = {c["id"]: c["handle"] for c in db.execute("SELECT id, handle FROM creator")}
    (config.ensure_state() / "reports" / f"drops-{today.isoformat()}.json").write_text(
        json.dumps({names[i]: w for i, w in dropped.items()}, indent=1))
    result["_drafts"] = drafts
    return result


def draft_followups(db, today: dt.date, settings: dict) -> list:
    """Follow-up drafts (dry run: files only). None unless settings.followup_note holds one new thing to say."""
    note = (settings.get("followup_note") or "").strip()
    if not note:
        return []
    out, ddir = [], config.ensure_state() / "drafts"
    for r in due_followups(db, today):
        c = db.execute("SELECT * FROM creator WHERE id=?", (r["creator_id"],)).fetchone()
        subject, body = draft.follow_up(c["name"], note, draft.utm_content(c["handle"], True), r["subject"], settings)
        if draft.own_checks(body, first=False, subject=subject) or draft.guard_check(subject, body, followup=True):
            continue
        name = f"{today.isoformat()}-followup-{draft.slug(c['handle'])}.md"
        (ddir / name).write_text(f"---\nrecipient: @{c['handle']}\nto: {c['contact_route']}\nsubject: {subject}\n"
                                 f"status: DRY RUN follow-up, send as a real reply in the original thread\n---\n\n{body}", encoding="utf-8")
        out.append(name)
    return out
