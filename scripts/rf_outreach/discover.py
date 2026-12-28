"""Twitch streamer discovery through the official Helix API only. Finds small English-language streamers who streamed
a comparable turn-based tactics game recently and adds them as creator rows (list_kind "twitch-discovered"). The normal
filters, scoring and drafting then handle them. Nothing here contacts anyone, scrapes twitch.tv or uses another site.

Sources: /helix/streams?game_id= (live now, viewer_count) and /helix/videos?game_id=&period=month&type=archive (past
broadcasts, which name users even when nobody is live). Helix returns no email: the only contact route is a business
address the streamer wrote in their own channel title or profile description."""
import datetime as dt
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, parse, store

API = "https://api.twitch.tv/helix/"
SOURCE = "twitch-api"
LIST_KIND = "twitch-discovered"
NO_CREDENTIALS = """Twitch discovery needs a Twitch developer app. Nothing was created or called.

To enable it, Ben:
  1. Opens https://dev.twitch.tv/console and signs in.
  2. Registers an application: any name, OAuth Redirect URL http://localhost, Category "Application Integration".
  3. Opens Manage on the new app, copies the Client ID, and creates a New Secret.
  4. Saves the two values in the state folder ({state}), one value per file, no extra text:
       twitch_client_id        the Client ID
       twitch_client_secret    the Client Secret
     (or sets RF_TWITCH_CLIENT_ID and RF_TWITCH_CLIENT_SECRET in the environment).
  5. Runs: cli.py discover-twitch
"""


class HelixError(Exception):
    def __init__(self, status: int, headers=None):
        super().__init__(f"HTTP {status}")
        self.status, self.headers = status, headers or {}


def http_helix(url, headers):
    """GET -> (json, response headers). Raises HelixError on an HTTP error status."""
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 (fixed https host above)
            return json.loads(r.read().decode()), dict(r.headers.items())
    except urllib.error.HTTPError as e:
        raise HelixError(e.code, dict(e.headers.items()))


class BudgetExhausted(Exception):
    pass


class Helix:
    """Counts every GET against a budget, backs off when Ratelimit-Remaining runs low, and stops on 429."""

    def __init__(self, auth, fetch=http_helix, budget: int = config.TWITCH_CALL_BUDGET, sleep=time.sleep):
        self.auth, self.fetch, self.budget, self.sleep, self.used = auth, fetch, budget, sleep, 0
        self.rate_limited = False

    def get(self, path: str, params) -> dict:
        if self.rate_limited:
            raise BudgetExhausted("rate limited")
        if self.used >= self.budget:
            raise BudgetExhausted("call budget used up")
        self.used += 1
        url = API + path + "?" + urllib.parse.urlencode(params, doseq=True)
        try:
            data, hdr = self.fetch(url, self.auth._headers())
        except HelixError as e:
            if e.status == 429:
                self.rate_limited = True
                raise BudgetExhausted("rate limited (429)")
            raise
        h = {k.lower(): v for k, v in (hdr or {}).items()}
        try:
            if int(h.get("ratelimit-remaining", "100")) <= 2:
                wait = max(0.0, float(h.get("ratelimit-reset", "0")) - time.time())
                if wait > 65:
                    self.rate_limited = True
                else:
                    self.sleep(wait + 1)
        except ValueError:
            pass
        return data

    def pages(self, path: str, params: dict, max_pages: int):
        """Yield data rows page by page, following pagination.cursor."""
        cursor = None
        for _ in range(max_pages):
            p = dict(params, first=100)
            if cursor:
                p["after"] = cursor
            r = self.get(path, p)
            yield from r.get("data", [])
            cursor = (r.get("pagination") or {}).get("cursor")
            if not cursor:
                return


# ---------------------------------------------------------------- games
def resolve_games(db, helix: Helix, names: list, today: dt.date) -> dict:
    """{configured name: [(game_id, helix game name)]}. Cached in the state db; a miss is cached for 30 days. An exact
    /games?name= lookup first; a family name with no exact category ("Fire Emblem") falls back to /search/categories and
    keeps categories whose name starts with it."""
    out = {}
    for name in names:
        rows = db.execute("SELECT game_id, game_name, resolved_at FROM twitch_game WHERE name=?", (name.lower(),)).fetchall()
        found = [(r["game_id"], r["game_name"]) for r in rows if r["game_id"]]
        recent_miss = any(not r["game_id"] and (today - dt.date.fromisoformat(r["resolved_at"])).days < 30 for r in rows)
        if found:
            out[name] = found
            continue
        if recent_miss:
            continue
        got = [(g["id"], g["name"]) for g in helix.get("games", {"name": name}).get("data", [])]
        if not got:
            low = name.lower()
            cats = helix.get("search/categories", {"query": name, "first": 20}).get("data", [])
            got = [(g["id"], g["name"]) for g in cats if g["name"].lower().startswith(low)][:5]
        if got:
            for gid, gname in got:
                db.execute("INSERT OR REPLACE INTO twitch_game(name, game_id, game_name, resolved_at) VALUES(?,?,?,?)",
                           (name.lower(), gid, gname, today.isoformat()))
            out[name] = got
        else:
            db.execute("INSERT OR REPLACE INTO twitch_game(name, game_id, game_name, resolved_at) VALUES(?,?,?,?)",
                       (name.lower(), "", "", today.isoformat()))
        db.commit()
    return out


# ---------------------------------------------------------------- email
EMAIL_CONTEXT_RE = re.compile(r"agency|management|managed by|represented by|represent(?:ation|s)|talent|sponsor|advertis|"
                              r"on behalf of", re.I)


def extract_email(texts: list, db=None) -> str:
    """The streamer's own business email from their channel title and description, or "". Rejects addresses on an agency
    or sponsor domain, agency-style local parts, addresses introduced by agency wording, and suppressed domains."""
    for text in texts:
        t = parse.deobfuscate(text or "")
        for m in parse.EMAIL_RE.finditer(t):
            email = m.group(0).rstrip(".").lower()
            local, _, domain = email.partition("@")
            if local in config.AGENCY_LOCAL_PARTS or any(p in domain for p in config.AGENCY_DOMAIN_PARTS):
                continue
            if domain == "example.com":
                continue
            if EMAIL_CONTEXT_RE.search(t[max(0, m.start() - 60):m.start()]):
                continue
            if db is not None and db.execute("SELECT 1 FROM suppression WHERE (kind='email' AND value=?) OR (kind='domain' AND value=?)",
                                             (email, domain)).fetchone():
                continue
            return email
    return ""


# ---------------------------------------------------------------- discovery
def _collect(helix: Helix, games: dict, reserve: int, stats: dict) -> dict:
    """{user_id: {login, name, games, dates, max_viewers, live, vods}} from live streams and recent archives."""
    users = {}
    limit = max(0, helix.budget - reserve)

    def user(uid, login, name):
        return users.setdefault(uid, {"id": uid, "login": login, "name": name, "games": set(), "dates": set(),
                                      "max_viewers": None, "vods": {}})
    try:
        for cname, found in games.items():
            for gid, gname in found:
                if helix.used >= limit:
                    raise BudgetExhausted("discovery share of the budget used up")
                for s in helix.pages("streams", {"game_id": gid, "language": "en"}, max_pages=3):
                    if s.get("language") not in (None, "en"):
                        stats["not_english"] += 1
                        continue
                    u = user(s["user_id"], s["user_login"], s.get("user_name") or s["user_login"])
                    u["games"].add(cname)
                    u["dates"].add(s["started_at"][:10] if s.get("started_at") else "")
                    u["max_viewers"] = max(u["max_viewers"] or 0, int(s.get("viewer_count", 0)))
                if helix.used >= limit:
                    raise BudgetExhausted("discovery share of the budget used up")
                for v in helix.pages("videos", {"game_id": gid, "period": "month", "type": "archive", "language": "en"}, max_pages=2):
                    if v.get("language") not in (None, "en"):
                        stats["not_english"] += 1
                        continue
                    u = user(v["user_id"], v["user_login"], v.get("user_name") or v["user_login"])
                    u["games"].add(cname)
                    d = v["created_at"][:10]
                    u["dates"].add(d)
                    u["vods"][v["url"]] = {"title": f"{v['title'].strip()} | {gname}", "date": d, "url": v["url"]}
    except BudgetExhausted as e:
        stats["stopped"] = str(e)
    return users


def discover(db, helix: Helix, today: dt.date, names: list = None) -> dict:
    stats = {"games_resolved": 0, "candidates": 0, "added": 0, "updated": 0, "not_english": 0, "out_of_band": 0,
             "already_known": 0, "email_known": 0, "suppressed": 0, "no_email": 0, "size_unknown": 0, "stopped": ""}
    try:
        games = resolve_games(db, helix, names or config.twitch_games(), today)
        stats["games_resolved"] = len(games)
        users = _collect(helix, games, reserve=40 if helix.budget >= 80 else helix.budget // 2, stats=stats)
    except BudgetExhausted as e:
        stats["stopped"] = str(e)
        users = {}
    stats["candidates"] = len(users)

    # Drop what the live viewer count already rules out, and users we know under another list, before spending calls.
    keep = []
    for u in users.values():
        key = store.creator_key("twitch", u["login"])
        row = db.execute("SELECT list_kind FROM creator WHERE key=?", (key,)).fetchone()
        if row is not None and row["list_kind"] != LIST_KIND:
            stats["already_known"] += 1
        elif u["max_viewers"] is not None and not config.TWITCH_MIN_VIEWERS <= u["max_viewers"] <= config.TWITCH_MAX_VIEWERS:
            stats["out_of_band"] += 1
        else:
            keep.append(u)

    info = {}
    try:
        for i in range(0, len(keep), 100):
            chunk = keep[i:i + 100]
            ids = [u["id"] for u in chunk]
            usr = {x["id"]: x for x in helix.get("users", {"id": ids}).get("data", [])}
            ch = {x["broadcaster_id"]: x for x in helix.get("channels", {"broadcaster_id": ids}).get("data", [])}
            for u in chunk:
                info[u["id"]] = (usr.get(u["id"], {}), ch.get(u["id"], {}))
    except BudgetExhausted as e:
        stats["stopped"] = str(e)

    followers_ok = True
    for u in keep:
        if u["id"] not in info:
            continue
        usr, ch = info[u["id"]]
        if ch.get("broadcaster_language", "en") != "en":
            stats["not_english"] += 1
            continue
        email = extract_email([ch.get("title", ""), usr.get("description", "")], db)
        if not email:
            stats["no_email"] += 1
        elif db.execute("SELECT 1 FROM creator WHERE contact_kind='email' AND lower(contact_route)=? AND key!=?",
                        (email, store.creator_key("twitch", u["login"]))).fetchone():
            stats["email_known"] += 1
            continue
        size, kind = u["max_viewers"], "viewers"
        if size is None:
            size, kind = None, "unknown"
            # The follower total only matters for a row that could be drafted, so only addresses we found get the call.
            if email and followers_ok:
                try:
                    r = helix.get("channels/followers", {"broadcaster_id": u["id"], "first": 1})
                    if r.get("total") is not None:
                        size, kind = int(r["total"]), "followers"
                except HelixError:
                    followers_ok = False   # the app token is not allowed: stop asking, keep the rows with unknown size
                except BudgetExhausted as e:
                    stats["stopped"] = str(e)
        if kind == "unknown":
            stats["size_unknown"] += 1
        _save(db, u, usr, ch, email, size, kind, today, stats)
    db.commit()
    stats["calls"] = helix.used
    return stats


def _save(db, u, usr, ch, email, size, kind, today, stats):
    login = usr.get("login") or u["login"]
    key = store.creator_key("twitch", login)
    games = sorted(u["games"])
    vods = sorted(u["vods"].values(), key=lambda v: v["date"], reverse=True)[:5]
    dates = [d for d in u["dates"] if d]
    last = max(dates) if dates else None
    if u["max_viewers"] is not None:
        last = today.isoformat()   # live now
    pseudo = {"name": usr.get("display_name") or u["name"], "handle": login, "url": f"https://www.twitch.tv/{login}",
              "contact_kind": "email" if email else "none", "contact_route": email}
    if store.suppressed(db, pseudo):
        stats["suppressed"] += 1
        return
    existing = db.execute("SELECT id, size, size_kind FROM creator WHERE key=?", (key,)).fetchone()
    if existing is None:
        store.upsert_creator(db, dict(
            platform="twitch", handle=login, name=pseudo["name"], url=pseudo["url"], language="english", size=size,
            size_kind=kind, last_active=last, list_as_of=today.isoformat(), list_kind=LIST_KIND, list_fit=3, ai_note="",
            contact_kind=pseudo["contact_kind"], contact_route=email, source="twitch-discovery", games=games, raw_row=""))
        stats["added"] += 1
    else:
        if existing["size_kind"] == "viewers" and existing["size"] and (kind != "viewers" or size < existing["size"]):
            size, kind = existing["size"], "viewers"   # keep the largest live count seen
        stats["updated"] += 1
    db.execute("UPDATE creator SET size=?, size_kind=?, last_active=?, last_active_src='api', verified_at=?, about_text=?, "
               "contact_kind=?, contact_route=?, games=?, raw_row=?, language='english' WHERE key=?",
               (size, kind, last, today.isoformat(), usr.get("description", "") or "", pseudo["contact_kind"], email,
                ",".join(games), (ch.get("title") or "")[:300], key))
    cid = db.execute("SELECT id FROM creator WHERE key=?", (key,)).fetchone()["id"]
    for v in vods:
        db.execute("INSERT OR IGNORE INTO signal(creator_id, kind, title, date, url, source) VALUES(?,?,?,?,?,?)",
                   (cid, "video", v["title"], v["date"], v["url"], SOURCE))
