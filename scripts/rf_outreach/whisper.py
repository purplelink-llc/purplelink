"""Twitch whisper outreach for streamers with no business email. Candidates, drafts, key assignment, the approval queue
and the send step. A whisper goes out only when Ben approved its queue item with --by-ben, at most WHISPER_DAY_CAP a day,
one at a time with random spacing. A Steam key belongs to one recipient for good and is never printed in full."""
import csv
import datetime as dt
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import config, draft, filters, guard, store, twitch_auth

KEY_RE = re.compile(r"\b[A-Z0-9]{5}(?:-[A-Z0-9]{5}){2}\b", re.I)
WHISPER_STEAM_RE = re.compile(re.escape(config.STEAM_URL) + r"\?utm_source=" + config.WHISPER_UTM_SOURCE +
                              r"&utm_campaign=[a-z0-9\-]+&utm_content=" + re.escape(config.WHISPER_UTM_PREFIX) + r"[a-z0-9_\-]+")
CLEAN_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._'\-]{0,38}")


def mask(key: str) -> str:
    return "..." + (key or "")[-4:]


def whisper_content(login: str) -> str:
    return config.WHISPER_UTM_PREFIX + re.sub(r"[^a-z0-9_\-]+", "-", login.lower()).strip("-")


def steam_link(content: str) -> str:
    return (f"{config.STEAM_URL}?utm_source={config.WHISPER_UTM_SOURCE}&utm_campaign={config.UTM_CAMPAIGN}"
            f"&utm_content={content}")


def pick_game_signal(signals: list):
    """(display game, signal) for the most recent dated video whose title names a tactics game, else (None, None)."""
    vids = sorted([s for s in signals if s.get("date") and s.get("url") and s.get("kind") == "video"],
                  key=lambda s: s["date"], reverse=True)[:5]
    for s in vids:
        for subject in draft.game_subjects(s["title"]):
            for key, display in draft.TACTICS_GAMES.items():
                if subject.startswith(key) and not subject[len(key):len(key) + 1].isalnum():
                    return display, s
    return None, None


def whisper_text(name: str, game: str, content: str, key: str = config.KEY_PLACEHOLDER) -> str:
    return (f"Hi {name}, I'm Ben. I'm making a turn-based tactics game called RubbleFront, mostly on my own. "
            f"You've had {game} on stream lately, so it might be up your alley. "
            f"Here's a Steam key to try it: {key}. Early Access starts January 12. "
            f"Steam page: {steam_link(content)}. The art is AI-generated, and the page says so. No need to reply.")


def whisper_problems(text: str) -> list:
    """Checks on a whisper with the key unfilled or filled. The cap is measured with a 17 character key (Steam key length)."""
    p = []
    measured = text.replace(config.KEY_PLACEHOLDER, "X" * 17) if config.KEY_PLACEHOLDER in text else text
    if len(measured) > config.WHISPER_CHAR_CAP:
        p.append(f"{len(measured)} characters (cap {config.WHISPER_CHAR_CAP})")
    urls = [u.rstrip(".,;)") for u in draft.URL_FIND_RE.findall(text)]
    if len(urls) != 1 or not WHISPER_STEAM_RE.fullmatch(urls[0]):
        p.append("exactly one tagged Steam link required, nothing else")
    if "—" in text or "–" in text:
        p.append("dash character")
    if "!" in text:
        p.append("exclamation mark")
    if draft.EMOJI_RE.search(text):
        p.append("emoji")
    low = text.lower()
    for w in draft.BANNED_WORDS:
        if w in low:
            p.append(f"banned phrase: {w}")
    return p


def greeting(creator) -> str:
    for cand in (draft.greeting_name(creator["name"] or ""), creator["handle"] or ""):
        if CLEAN_NAME_RE.fullmatch(cand or ""):
            return cand
    return creator["handle"]


# ---------------------------------------------------------------- candidates
def candidates(db, today: dt.date) -> tuple:
    """Twitch creators that pass every filter except no_contact_route, have no business email, and were never written to.
    -> (list of dicts, counts)."""
    counts = {"twitch_no_contact": 0, "dropped_by_filter": 0, "already_contacted": 0, "guard": 0, "off_genre": 0, "no_game": 0}
    rows = db.execute("SELECT * FROM creator WHERE platform='twitch' AND contact_kind='none' ORDER BY id").fetchall()
    passing = []
    for c in rows:
        counts["twitch_no_contact"] += 1
        why = [w for w in filters.static_reasons(db, c, today, False, store) if w[0] != "no_contact_route"]
        if why:
            counts["dropped_by_filter"] += 1
            continue
        if db.execute("SELECT 1 FROM message WHERE creator_id=?", (c["id"],)).fetchone():
            counts["already_contacted"] += 1
            continue
        passing.append(c)
    if passing:
        flagged = guard.check_rows([{"name": c["name"], "email": "", "notes": (c["raw_row"] or "")[:1500], "institution": ""} for c in passing])
        keep = []
        for i, c in enumerate(passing):
            if i in flagged:
                counts["guard"] += 1
            else:
                keep.append(c)
        passing = keep
    out = []
    for c in passing:
        sig = [dict(s) for s in db.execute("SELECT * FROM signal WHERE creator_id=?", (c["id"],)).fetchall()
               if (s["source"] or "").endswith("-api")]
        if filters.off_genre(c, sig):
            counts["off_genre"] += 1
            continue
        game, s = pick_game_signal(sig)
        if not game:
            counts["no_game"] += 1
            continue
        content = whisper_content(c["handle"])
        text = whisper_text(greeting(c), game, content)
        probs = whisper_problems(text)
        if probs:
            counts["guard"] += 1
            continue
        out.append({"creator": c, "score": filters.fit_score(c, sig), "game": game, "signal": s, "content": content, "text": text})
    out.sort(key=lambda d: (-d["score"], d["creator"]["handle"].lower()))
    counts["candidates"] = len(out)
    return out, counts


# ---------------------------------------------------------------- queue
def queue_root() -> Path:
    return Path(os.environ.get("PURPLELINK_QUEUE") or Path.home() / ".purplelink" / "queue")


def _oneline(s: str) -> str:
    return re.sub(r"[`\r\n]+", " ", s or "").strip()


def queue_item_text(d, today: dt.date) -> str:
    c, s = d["creator"], d["signal"]
    exp = (today + dt.timedelta(days=7)).isoformat()
    return (
        "---\n"
        f"job: {config.WHISPER_JOB}\nmodel: none\nkind: email\ntarget: \"twitch whisper: @{c['handle']}\"\n"
        "executor: claude-code\nrisk: low\neffort_minutes: 1\n"
        f"expires: {exp}\nexpected_effect: \"0 to 1 replies per 10 whispers (estimate)\"\n"
        f"ledger: {config.WHISPER_LEDGER}\nneeds_ben: true\n---\n"
        "## Ask\nSend this Twitch whisper from the owner's own account to a streamer who lists no business email. "
        "It carries one tracked Steam key, attached when it is sent.\n\n"
        "## Why now\n- Early Access is set for January 12; the streamer had a comparable tactics game on stream recently.\n"
        f"- Fit score {d['score']}.\n\n"
        f"## Draft\n```\n{d['text']}\n```\n\n"
        f"## Verify\n- Stream title: {_oneline(s['title'])} ({s['date']}), {s['url']}\n"
        "- Checks in scripts/rf_outreach/whisper.py: length, one tagged link, no dashes or exclamation marks.\n"
        "- The key is not in this item. cli.py assign attaches one unused key; send-whispers skips an item with no key.\n\n"
        "## If approved\n`cli.py send-whispers` sends it (at most 10 a day, 20 to 60 seconds apart) and marks it done.\n\n"
        "## If rejected\nGive a reason code.\n\n"
        f"## Evidence\nStream title: {_oneline(s['title'])}\nDate: {s['date']}\nVOD: {s['url']}\n"
    )


def queue_lint_offline(text: str, today: dt.date) -> list:
    """The queue's own lint on an item, against an empty temporary queue, offline. Returns problems."""
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "item.md"
        f.write_text(text.replace("---\n", f"---\nid: q-test-1\ncreated: {today.isoformat()}\nstatus: pending\n", 1), encoding="utf-8")
        env = dict(os.environ, PURPLELINK_QUEUE=str(Path(td) / "q"))
        p = subprocess.run([sys.executable, str(config.queue_script()), "lint", str(f), "--offline"], capture_output=True, text=True, env=env, timeout=60)
    if p.returncode == 0:
        return []
    return [l.strip("- ").strip() for l in p.stdout.splitlines() if l.startswith("  -")] or [(p.stdout + p.stderr)[:200]]


def queue_new(text: str) -> str:
    """Add an item through approval_queue.py new. -> queue id, or '' when refused."""
    offline = ["--offline"] if os.environ.get("RF_QUEUE_OFFLINE") == "1" else []
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "item.md"
        f.write_text(text, encoding="utf-8")
        p = subprocess.run([sys.executable, str(config.queue_script()), "new", str(f)] + offline, capture_output=True, text=True, timeout=120)
    m = re.search(r"(q-[\w\-]+) -> (\w[\w\-]*)", p.stdout)
    return m.group(1) if m and m.group(2) == "pending" else ""


def queue_whispers(db, drafts: list, today: dt.date, limit: int = None) -> list:
    used = db.execute("SELECT COUNT(*) FROM message WHERE kind='whisper' AND substr(queued_at,1,10)=?", (today.isoformat(),)).fetchone()[0]
    room = max(0, config.WHISPER_DAY_CAP - used)
    if limit is not None:
        room = min(room, limit)
    now = dt.datetime.combine(today, dt.datetime.now().time()).isoformat(timespec="seconds")
    out = []
    for d in drafts[:room]:
        c = d["creator"]
        qid = queue_new(queue_item_text(d, today))
        if not qid:
            out.append((c["handle"], "queue refused"))
            continue
        db.execute("INSERT INTO message(creator_id, kind, subject, body, status, utm_content, guard_result, created_at, queued_at, queue_id) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?)", (c["id"], "whisper", "", d["text"], "queued", d["content"], "pass", now, now, qid))
        db.commit()
        out.append((c["handle"], qid))
    return out


def parse_front(text: str) -> dict:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    fm = {}
    for line in (m.group(1) if m else "").splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"')
    return fm


def approved_item(qid: str, body_expected: str) -> tuple:
    """(ok, reason). The queue item must sit in approved/, carry needs_ben: true and this job's name, and its Draft must
    still be the stored text. needs_ben items can only be approved with --by-ben (approval_queue.cmd_approve)."""
    for p in (queue_root() / "approved").glob("*.md"):
        text = p.read_text(encoding="utf-8")
        fm = parse_front(text)
        if fm.get("id") != qid:
            continue
        if fm.get("job") != config.WHISPER_JOB or fm.get("needs_ben", "").lower() not in ("true", "yes", "1"):
            return False, "queue item is not a needs_ben whisper item"
        if fm.get("status") != "approved":
            return False, "queue item is not approved"
        m = re.search(r"## Draft\n```\n(.*?)\n```", text, re.S)
        if not m or m.group(1) != body_expected:
            return False, "queue item text no longer matches the stored whisper"
        return True, ""
    return False, "not approved yet"


# ---------------------------------------------------------------- keys
def import_keys(db, csv_path: Path, today: dt.date) -> dict:
    found, seen = [], set()
    with open(csv_path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.reader(fh):
            for cell in row:
                for k in KEY_RE.findall(cell):
                    k = k.upper()
                    if k not in seen:
                        seen.add(k)
                        found.append(k)
    new = 0
    for k in found:
        cur = db.execute("INSERT OR IGNORE INTO steam_key(key, imported_at, status) VALUES(?,?, 'unused')", (k, today.isoformat()))
        new += cur.rowcount
    db.commit()
    return {"keys_in_file": len(found), "imported": new, "already_known": len(found) - new}


def assign_keys(db, today: dt.date) -> dict:
    """One unused key per queued whisper that has none. Records recipient, channel and date. Never reassigns."""
    msgs = db.execute("SELECT m.id, m.creator_id, c.handle FROM message m JOIN creator c ON c.id=m.creator_id "
                      "WHERE m.kind='whisper' AND m.status='queued' AND NOT EXISTS (SELECT 1 FROM steam_key k WHERE k.message_id=m.id) "
                      "ORDER BY m.id").fetchall()
    done, short = [], 0
    for m in msgs:
        k = db.execute("SELECT key FROM steam_key WHERE status='unused' ORDER BY imported_at, rowid LIMIT 1").fetchone()
        if not k:
            short += 1
            continue
        db.execute("UPDATE steam_key SET status='assigned', creator_id=?, message_id=?, channel='twitch-whisper', assigned_at=? "
                   "WHERE key=? AND status='unused'", (m["creator_id"], m["id"], today.isoformat(), k["key"]))
        done.append((m["handle"], mask(k["key"])))
    db.commit()
    return {"assigned": done, "without_key": short,
            "unused_left": db.execute("SELECT COUNT(*) FROM steam_key WHERE status='unused'").fetchone()[0]}


# ---------------------------------------------------------------- send
def attempts_today(db, today: dt.date) -> int:
    return db.execute("SELECT COUNT(*) FROM whisper_log WHERE substr(attempted_at,1,10)=?", (today.isoformat(),)).fetchone()[0]


def queue_done(qid: str, result: str) -> None:
    subprocess.run([sys.executable, str(config.queue_script()), "done", qid, "--result", result], capture_output=True, text=True, timeout=60)


BLOCK_RE = re.compile(r"settings|block|not (?:allow|accept)|prevent|privacy|whispers? (?:are )?(?:disabled|off)", re.I)


def send_whispers(db, user: "twitch_auth.TwitchUser", today: dt.date, dry_run: bool = False, sleep=time.sleep,
                  rng=random.uniform, say=print, limit: int = None) -> dict:
    """Send approved whispers. Returns a summary with no key in it. Stops at the first 4xx that is not a blocked recipient."""
    res = {"sent": 0, "blocked": 0, "skipped": [], "stopped": ""}
    cap_left = config.WHISPER_DAY_CAP - attempts_today(db, today)
    if limit is not None:
        cap_left = min(cap_left, limit)
    if cap_left <= 0:
        res["stopped"] = "daily cap reached"
        return res
    ready = []
    for m in db.execute("SELECT m.*, c.handle FROM message m JOIN creator c ON c.id=m.creator_id WHERE m.kind='whisper' AND m.status='queued' ORDER BY m.id"):
        ok, why = approved_item(m["queue_id"], m["body"])
        if not ok:
            res["skipped"].append((m["handle"], why))
            continue
        k = db.execute("SELECT key FROM steam_key WHERE message_id=? AND status='assigned'", (m["id"],)).fetchone()
        if not k:
            res["skipped"].append((m["handle"], "no key assigned"))
            continue
        text = m["body"].replace(config.KEY_PLACEHOLDER, k["key"])
        if whisper_problems(text) or config.KEY_PLACEHOLDER in text:
            res["skipped"].append((m["handle"], "whisper failed its checks"))
            continue
        ready.append((m, k["key"], text))
    ready = ready[:cap_left]
    if dry_run:
        for m, key, text in ready:
            say(f"would send to @{m['handle']}: " + text.replace(key, mask(key)))
        res["would_send"] = len(ready)
        return res
    if not ready:
        return res
    me = user.verify()
    for i, (m, key, text) in enumerate(ready):
        if i:
            sleep(rng(*config.WHISPER_SPACING))
        if config.paused():
            res["stopped"] = "PAUSE file appeared"
            break
        st, body, _ = user.request("GET", "users", params={"login": m["handle"].lower()})
        if st != 200 or not body.get("data"):
            res["stopped"] = f"could not resolve @{m['handle']} (HTTP {st})"
            break
        to_id = body["data"][0]["id"]
        # The key is spent before the request: a crash or a failed send never lets it go to anyone else.
        db.execute("UPDATE steam_key SET status='spent', spent_at=? WHERE key=?", (dt.datetime.now().isoformat(timespec="seconds"), key))
        db.commit()
        st, body, _ = user.request("POST", "whispers", params={"from_user_id": me["user_id"], "to_user_id": to_id}, json_body={"message": text})
        stamp = dt.datetime.combine(today, dt.datetime.now().time()).isoformat(timespec="seconds")  # the day attempts_today counts
        err = str(body.get("message", "")) if isinstance(body, dict) else ""
        if st in (200, 204):
            db.execute("INSERT INTO whisper_log(message_id, attempted_at, outcome, http_status) VALUES(?,?,?,?)", (m["id"], stamp, "sent", st))
            db.execute("INSERT INTO send(message_id, sent_at, note) VALUES(?,?,?)", (m["id"], stamp, "twitch whisper"))
            db.execute("UPDATE message SET status='sent' WHERE id=?", (m["id"],))
            db.commit()
            queue_done(m["queue_id"], f"whisper sent, key ending {key[-4:]}")
            res["sent"] += 1
        elif st == 403 and BLOCK_RE.search(err):
            db.execute("INSERT INTO whisper_log(message_id, attempted_at, outcome, http_status, note) VALUES(?,?,?,?,?)",
                       (m["id"], stamp, "blocked", st, "recipient blocks whispers"))
            db.execute("UPDATE message SET status='blocked' WHERE id=?", (m["id"],))
            db.commit()
            queue_done(m["queue_id"], "recipient blocks whispers; not delivered, key spent")
            res["blocked"] += 1
        else:
            db.execute("INSERT INTO whisper_log(message_id, attempted_at, outcome, http_status, note) VALUES(?,?,?,?,?)",
                       (m["id"], stamp, "failed", st, err[:200]))
            db.execute("UPDATE message SET status='failed' WHERE id=?", (m["id"],))
            db.commit()
            res["stopped"] = f"HTTP {st} for @{m['handle']}: {err[:120]}"
            break
    return res
