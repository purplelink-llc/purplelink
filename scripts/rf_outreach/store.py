"""SQLite state: creator, signal, message, send, reply, coverage, suppression (spec section 4)."""
import datetime as dt
import sqlite3

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS creator(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE, platform TEXT, handle TEXT, name TEXT, url TEXT, language TEXT,
  size INTEGER, size_kind TEXT, last_active TEXT, last_active_src TEXT, verified_at TEXT, list_as_of TEXT,
  list_kind TEXT, list_fit INTEGER, ai_policy_flag TEXT, ai_note TEXT, about_text TEXT, contact_kind TEXT,
  contact_route TEXT, fit_score REAL, source TEXT, games TEXT, raw_row TEXT);
CREATE TABLE IF NOT EXISTS signal(
  id INTEGER PRIMARY KEY, creator_id INTEGER, kind TEXT, title TEXT, date TEXT, url TEXT, source TEXT,
  UNIQUE(creator_id, kind, title, date));
CREATE TABLE IF NOT EXISTS message(
  id INTEGER PRIMARY KEY, creator_id INTEGER, kind TEXT, subject TEXT, body TEXT, status TEXT,
  utm_content TEXT UNIQUE, guard_result TEXT, created_at TEXT, queued_at TEXT, queue_id TEXT);
CREATE TABLE IF NOT EXISTS send(id INTEGER PRIMARY KEY, message_id INTEGER, sent_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS reply(id INTEGER PRIMARY KEY, creator_id INTEGER, received_at TEXT, kind TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS coverage(id INTEGER PRIMARY KEY, creator_id INTEGER, url TEXT UNIQUE, date TEXT);
CREATE TABLE IF NOT EXISTS twitch_game(
  name TEXT, game_id TEXT, game_name TEXT, resolved_at TEXT, PRIMARY KEY(name, game_id));
CREATE TABLE IF NOT EXISTS steam_key(
  key TEXT PRIMARY KEY, imported_at TEXT, status TEXT DEFAULT 'unused', creator_id INTEGER, message_id INTEGER,
  channel TEXT, assigned_at TEXT, spent_at TEXT);
CREATE TABLE IF NOT EXISTS whisper_log(
  id INTEGER PRIMARY KEY, message_id INTEGER, attempted_at TEXT, outcome TEXT, http_status INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS suppression(
  id INTEGER PRIMARY KEY, kind TEXT, value TEXT, reason TEXT, source TEXT, UNIQUE(kind, value));
"""


def connect(path=None) -> sqlite3.Connection:
    config.ensure_state()
    db = sqlite3.connect(str(path or config.state_dir() / "outreach.db"))
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def creator_key(platform: str, handle: str) -> str:
    return f"{platform}:{handle.lower()}"


def upsert_creator(db, r: dict) -> int:
    """Insert or refresh a list row. API-verified fields (last_active_src api, size from the API) are not overwritten by
    list data."""
    key = creator_key(r["platform"], r["handle"])
    cur = db.execute("SELECT id, last_active_src FROM creator WHERE key=?", (key,)).fetchone()
    vals = dict(key=key, platform=r["platform"], handle=r["handle"], name=r["name"], url=r["url"], language=r["language"],
                size=r["size"], size_kind=r["size_kind"], last_active=r["last_active"], last_active_src="list",
                list_as_of=r["list_as_of"], list_kind=r["list_kind"], list_fit=r["list_fit"], ai_note=r["ai_note"],
                contact_kind=r["contact_kind"], contact_route=r["contact_route"], source=r["source"],
                games=",".join(r.get("games", [])), raw_row=r.get("raw_row", ""))
    if cur is None:
        cols = ",".join(vals)
        db.execute(f"INSERT INTO creator({cols}) VALUES({','.join('?' * len(vals))})", list(vals.values()))
        cid = db.execute("SELECT id FROM creator WHERE key=?", (key,)).fetchone()["id"]
    else:
        cid = cur["id"]
        if cur["last_active_src"] == "api":
            for k in ("last_active", "last_active_src", "size", "size_kind"):
                vals.pop(k)
        sets = ",".join(f"{k}=?" for k in vals)
        db.execute(f"UPDATE creator SET {sets} WHERE id=?", list(vals.values()) + [cid])
    for it in r.get("items", []):
        db.execute("INSERT OR IGNORE INTO signal(creator_id, kind, title, date, url, source) VALUES(?,?,?,?,?,?)",
                   (cid, "video" if it.get("quoted") else "topic", it["title"], "" if it.get("approx") else (it["date"] or ""), it["url"], "list:" + r["source"]))
    return cid


def add_suppression(db, kind: str, value: str, reason: str, source: str = "") -> None:
    value = (value or "").strip().lower()
    if value:
        db.execute("INSERT OR IGNORE INTO suppression(kind, value, reason, source) VALUES(?,?,?,?)", (kind, value, reason, source))


def suppressed(db, creator) -> str:
    """Reason string when the creator is on the suppression list (by name, handle, url or email), else ''."""
    keys = [("name", creator["name"]), ("handle", creator["handle"]), ("name", creator["handle"]), ("url", creator["url"])]
    if creator["contact_kind"] == "email":
        keys.append(("email", creator["contact_route"]))
        keys.append(("domain", creator["contact_route"].rsplit("@", 1)[-1]))
    for kind, val in keys:
        if not val:
            continue
        row = db.execute("SELECT reason FROM suppression WHERE (kind=? OR (?='name' AND kind='handle')) AND value=?",
                         (kind, kind, val.lower())).fetchone()
        if row:
            return row["reason"]
    return ""


def counts_for_caps(db, today: dt.date) -> tuple:
    """(today, last 7 days) first-touch messages actually queued or sent. Dry-run drafts never reach this table."""
    d = db.execute("SELECT COUNT(*) FROM message WHERE kind='first' AND status IN ('queued','sent') AND substr(queued_at,1,10)=?",
                   (today.isoformat(),)).fetchone()[0]
    since = (today - dt.timedelta(days=6)).isoformat()
    w = db.execute("SELECT COUNT(*) FROM message WHERE kind='first' AND status IN ('queued','sent') AND substr(queued_at,1,10)>=?",
                   (since,)).fetchone()[0]
    return d, w
