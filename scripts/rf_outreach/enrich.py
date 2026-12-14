"""Live activity checks. YouTube Data API v3 (channels.list and playlistItems.list only; never search.list) and the
Twitch Helix API. Each runs only when its credential exists; without one the caller is told what is missing.

Credentials: RF_YOUTUBE_API_KEY or state/youtube_api_key; RF_TWITCH_CLIENT_ID and RF_TWITCH_CLIENT_SECRET or the files
twitch_client_id and twitch_client_secret in the state folder. Nothing here creates a key or an account."""
import datetime as dt
import json
import sys
from pathlib import Path
import urllib.parse
import urllib.request

from . import config

YT = "https://www.googleapis.com/youtube/v3/"


def http_json(url, headers=None, data=None, timeout=20):
    req = urllib.request.Request(url, headers=headers or {}, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed https hosts above)
        return json.loads(r.read().decode())


def oauth_service(channel_key: str = "rubblefront"):
    """A read-only YouTube client from the stored OAuth token of one registered channel (scripts/yt-channels.json),
    loaded the way scripts/yt_guard.py loads it: in memory, refreshed in memory, the token file is never rewritten, and
    only channels.list and playlistItems.list are ever called with it. Returns None when the registry entry, the token
    file or the Google client libraries are missing. Nothing is printed."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import yt_guard
        ch = yt_guard.get_channel(channel_key)
        if ch.get("confirmed") is not True or not yt_guard.token_path(ch).exists():
            return None
        return yt_guard.build_service(yt_guard.token_path(ch))
    except Exception:
        return None


def credentials() -> dict:
    key = bool(config.secret("RF_YOUTUBE_API_KEY", "youtube_api_key"))
    return {
        "youtube": key or ("oauth" if oauth_service() is not None else False),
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


class YouTubeOAuth:
    """Same two calls as YouTube, through an authorised client. Used only when no API key exists."""

    def __init__(self, service, budget: int = 200):
        self.service, self.budget, self.used = service, budget, 0

    def _tick(self):
        if self.used >= self.budget:
            raise RuntimeError("call budget used up")
        self.used += 1

    def channel(self, handle: str):
        self._tick()
        items = self.service.channels().list(part="snippet,contentDetails,statistics", forHandle="@" + handle.lstrip("@")).execute().get("items") or []
        return items[0] if items else None

    def uploads(self, playlist_id: str, n: int = 5) -> list:
        self._tick()
        r = self.service.playlistItems().list(part="snippet", playlistId=playlist_id, maxResults=n).execute()
        return [{"title": i["snippet"]["title"], "date": i["snippet"]["publishedAt"][:10],
                 "url": "https://www.youtube.com/watch?v=" + i["snippet"].get("resourceId", {}).get("videoId", "")}
                for i in r.get("items", [])]


def youtube_client(budget: int = 200):
    key = config.secret("RF_YOUTUBE_API_KEY", "youtube_api_key")
    if key:
        return YouTube(key, budget=budget)
    svc = oauth_service()
    return YouTubeOAuth(svc, budget=budget) if svc is not None else None


def enrich_youtube(db, creator, yt, today: dt.date) -> str:
    ch = yt.channel(creator["handle"])
    if not ch:
        return "channel not found"
    ups = yt.uploads(ch["contentDetails"]["relatedPlaylists"]["uploads"])
    subs = ch.get("statistics", {})
    size = int(subs["subscriberCount"]) if "subscriberCount" in subs else creator["size"]
    last = max((u["date"] for u in ups), default=None)
    # No uploads returned means activity is unknown, not "as old as the list said": last_active stays empty and the
    # activity filter fails closed.
    db.execute("UPDATE creator SET size=?, size_kind='subscribers', last_active=?, last_active_src='api', verified_at=?, about_text=? WHERE id=?",
               (size, last, today.isoformat(), ch["snippet"].get("description", ""), creator["id"]))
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
               (last, today.isoformat(), user.get("description", ""), creator["id"]))
    for v in vids:
        db.execute("INSERT OR IGNORE INTO signal(creator_id, kind, title, date, url, source) VALUES(?,?,?,?,?,?)",
                   (creator["id"], "video", v["title"], v["date"], v["url"], "twitch-api"))
    db.commit()
    return "ok"
