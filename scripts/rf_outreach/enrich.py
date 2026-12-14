"""Live activity checks. YouTube Data API v3 (channels.list and playlistItems.list only; never search.list) and the
Twitch Helix API. Each runs only when its credential exists; without one the caller is told what is missing.

Credentials: RF_YOUTUBE_API_KEY or state/youtube_api_key; RF_TWITCH_CLIENT_ID and RF_TWITCH_CLIENT_SECRET or the files
twitch_client_id and twitch_client_secret in the state folder. Nothing here creates a key or an account."""
import datetime as dt
import json
import urllib.parse
import urllib.request

from . import config

YT = "https://www.googleapis.com/youtube/v3/"


def http_json(url, headers=None, data=None, timeout=20):
    req = urllib.request.Request(url, headers=headers or {}, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed https hosts above)
        return json.loads(r.read().decode())


def credentials() -> dict:
    return {
        "youtube": bool(config.secret("RF_YOUTUBE_API_KEY", "youtube_api_key")),
        "twitch": bool(config.secret("RF_TWITCH_CLIENT_ID", "twitch_client_id") and
                       config.secret("RF_TWITCH_CLIENT_SECRET", "twitch_client_secret")),
    }


class YouTube:
    def __init__(self, key: str, get=http_json, budget: int = 200):
        self.key, self.get, self.budget, self.used = key, get, budget, 0

    def _call(self, endpoint: str, **params):
        if self.used >= self.budget:
            raise RuntimeError("call budget used up")
        self.used += 1
        q = urllib.parse.urlencode(dict(params, key=self.key))
        return self.get(f"{YT}{endpoint}?{q}")

    def channel(self, handle: str):
        r = self._call("channels", part="snippet,contentDetails,statistics", forHandle="@" + handle.lstrip("@"))
        items = r.get("items") or []
        return items[0] if items else None

    def uploads(self, playlist_id: str, n: int = 5) -> list:
        r = self._call("playlistItems", part="snippet", playlistId=playlist_id, maxResults=n)
        out = []
        for it in r.get("items", []):
            sn = it["snippet"]
            vid = sn.get("resourceId", {}).get("videoId", "")
            out.append({"title": sn["title"], "date": sn["publishedAt"][:10], "url": f"https://www.youtube.com/watch?v={vid}"})
        return out


def enrich_youtube(db, creator, yt: YouTube, today: dt.date) -> str:
    ch = yt.channel(creator["handle"])
    if not ch:
        return "channel not found"
    ups = yt.uploads(ch["contentDetails"]["relatedPlaylists"]["uploads"])
    subs = ch.get("statistics", {})
    size = int(subs["subscriberCount"]) if "subscriberCount" in subs else creator["size"]
    last = max((u["date"] for u in ups), default=None)
    db.execute("UPDATE creator SET size=?, size_kind='subscribers', last_active=?, last_active_src='api', verified_at=?, about_text=? WHERE id=?",
               (size, last or creator["last_active"], today.isoformat(), ch["snippet"].get("description", ""), creator["id"]))
    for u in ups:
        db.execute("INSERT OR IGNORE INTO signal(creator_id, kind, title, date, url, source) VALUES(?,?,?,?,?,?)",
                   (creator["id"], "video", u["title"], u["date"], u["url"], "youtube-api"))
    db.commit()
    return "ok"


class Twitch:
    def __init__(self, client_id: str, secret: str, get=http_json, post=None):
        self.cid, self.secret, self.get = client_id, secret, get
        self.post = post or (lambda url, data: http_json(url, data=urllib.parse.urlencode(data).encode()))
        self.token = ""

    def _headers(self):
        if not self.token:
            r = self.post("https://id.twitch.tv/oauth2/token",
                          {"client_id": self.cid, "client_secret": self.secret, "grant_type": "client_credentials"})
            self.token = r["access_token"]
        return {"Client-Id": self.cid, "Authorization": "Bearer " + self.token}

    def last_videos(self, login: str, n: int = 5):
        u = self.get("https://api.twitch.tv/helix/users?" + urllib.parse.urlencode({"login": login}), self._headers())
        if not u.get("data"):
            return None, []
        uid = u["data"][0]["id"]
        v = self.get("https://api.twitch.tv/helix/videos?" + urllib.parse.urlencode({"user_id": uid, "first": n}), self._headers())
        return u["data"][0], [{"title": x["title"], "date": x["created_at"][:10], "url": x["url"]} for x in v.get("data", [])]


def enrich_twitch(db, creator, tw: Twitch, today: dt.date) -> str:
    user, vids = tw.last_videos(creator["handle"])
    if not user:
        return "user not found"
    last = max((v["date"] for v in vids), default=None)
    db.execute("UPDATE creator SET last_active=?, last_active_src='api', verified_at=?, about_text=? WHERE id=?",
               (last or creator["last_active"], today.isoformat(), user.get("description", ""), creator["id"]))
    for v in vids:
        db.execute("INSERT OR IGNORE INTO signal(creator_id, kind, title, date, url, source) VALUES(?,?,?,?,?,?)",
                   (creator["id"], "video", v["title"], v["date"], v["url"], "twitch-api"))
    db.commit()
    return "ok"
