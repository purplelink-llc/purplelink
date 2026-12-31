"""Instagram Reel and Facebook Page Reel legs of the RubbleFront daily post (Ben's yes, 2026-11-28).

Both go through the RubbleFront Facebook Page's own token (graph.facebook.com), stored with the pinned ids in
~/.purplelink/rubblefront-daily/meta-page.json (mode 600) by meta_install.py. Fail closed:

- no meta-page.json, or no Instagram account linked to the Page   -> that leg blocks
- the live Page name or Instagram username does not match the pins,
  or does not contain "rubblefront"                                -> that leg blocks (never another brand's account)
- every Reel is sent with is_ai_generated=true (Meta's AI label; Instagram container and Facebook video_reels finish)

The video goes up as bytes (Instagram resumable upload, Facebook rupload), so no public hosting is needed.
Standard library only; the token is never printed.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GRAPH = "https://graph.facebook.com/v23.0"
IG_RUPLOAD = "https://rupload.facebook.com/ig-api-upload/v23.0"
CONFIG = Path.home() / ".purplelink" / "rubblefront-daily" / "meta-page.json"
BRAND = "rubblefront"


def log(msg: str) -> None:
    print(f"[rf-daily] {msg}", flush=True)


def _call(method: str, url: str, token: str, data: dict | None = None, body: bytes | None = None,
          headers: dict | None = None, timeout: int = 60) -> dict:
    h = {"Authorization": f"OAuth {token}", **(headers or {})}
    payload = body
    if data is not None:
        payload = urllib.parse.urlencode(data).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=payload, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read() or b"{}").get("error", {})
        except ValueError:
            err = {}
        return {"error": f"{err.get('message', f'HTTP {e.code}')} (code {err.get('code', e.code)})"}
    except (urllib.error.URLError, TimeoutError) as e:
        return {"error": f"network: {e}"}


def load_config() -> dict | None:
    if not CONFIG.exists():
        log(f"BLOCK: no {CONFIG}; Ben runs video/rf-daily/meta_install.py once (see the rubblefront-daily-content skill)")
        return None
    c = json.loads(CONFIG.read_text())
    if not c.get("token") or not c.get("page_id"):
        log(f"BLOCK: {CONFIG} has no Page token or page id")
        return None
    return c


def check_identity(c: dict, platform: str) -> str | None:
    """None when the live account matches the pins, else the reason to block."""
    tok = c["token"]
    if platform == "facebook":
        r = _call("GET", f"{GRAPH}/{c['page_id']}?fields=name", tok)
        name = str(r.get("name", ""))
        if "error" in r:
            return f"Page lookup failed: {r['error']}"
        if name != c.get("page_name") or BRAND not in name.lower().replace(" ", ""):
            return f"Page is {name!r}, pinned {c.get('page_name')!r}"
        return None
    if not c.get("ig_user_id"):
        return "no Instagram account linked to the RubbleFront Page (link it in Meta Business Suite, rerun meta_install.py)"
    r = _call("GET", f"{GRAPH}/{c['ig_user_id']}?fields=username", tok)
    user = str(r.get("username", ""))
    if "error" in r:
        return f"Instagram lookup failed: {r['error']}"
    if user != c.get("ig_username") or BRAND not in user.lower():
        return f"Instagram account is {user!r}, pinned {c.get('ig_username')!r}"
    return None


def _wait_ig(c: dict, cid: str, tries: int = 60, pause: float = 5) -> str | None:
    drops = 0
    for _ in range(tries):
        s = _call("GET", f"{GRAPH}/{cid}?fields=status_code,status", c["token"])
        code = s.get("status_code")
        if code == "FINISHED":
            return None
        # A dropped status request says nothing about the video: ask again, up to 5 in all (one cost the 2026-12-30 post).
        if str(s.get("error", "")).startswith("network:") and drops < 5:
            drops += 1
        elif code == "ERROR" or "error" in s:
            return str(s)
        time.sleep(pause)
    return "container not FINISHED in time"


def post_instagram(day: Path, meta: dict, dry: bool) -> int:
    caption = meta["post"].get("instagram")
    if not caption:
        log("BLOCK: meta.json has no instagram caption (clip made before the Meta legs existed)")
        return 2
    c = load_config()
    if c is None:
        return 2
    why = check_identity(c, "instagram")
    if why:
        log(f"BLOCK: instagram identity: {why}")
        return 2
    if dry:
        log(f"instagram: would post Reel to @{c['ig_username']} with the AI label: {caption!r}")
        return 0
    video = (day / "clip.mp4").read_bytes()
    r = _call("POST", f"{GRAPH}/{c['ig_user_id']}/media", c["token"], data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption,
        "share_to_feed": "true", "is_ai_generated": "true"})
    if "id" not in r:
        log(f"instagram: container failed {r}")
        return 3
    cid = r["id"]
    up = _call("POST", f"{IG_RUPLOAD}/{cid}", c["token"], body=video,
               headers={"offset": "0", "file_size": str(len(video))}, timeout=300)
    if "error" in up or up.get("success") is False:
        # rupload can answer 400 ProcessingFailedError while the container still finishes (a 48 s LWYL Reel,
        # 2026-12-20): trust the container status below, not the upload reply.
        log(f"instagram: upload reply {up}; checking the container before giving up")
    err = _wait_ig(c, cid)
    if err:
        log(f"instagram: processing failed {err}")
        return 3
    pub = _call("POST", f"{GRAPH}/{c['ig_user_id']}/media_publish", c["token"], data={"creation_id": cid})
    if "id" not in pub:
        log(f"instagram: publish failed {pub}")
        return 3
    log(f"instagram: posted media {pub['id']}")
    return 0


def post_facebook(day: Path, meta: dict, dry: bool) -> int:
    caption = meta["post"].get("facebook")
    if not caption:
        log("BLOCK: meta.json has no facebook caption (clip made before the Meta legs existed)")
        return 2
    c = load_config()
    if c is None:
        return 2
    why = check_identity(c, "facebook")
    if why:
        log(f"BLOCK: facebook identity: {why}")
        return 2
    if dry:
        log(f"facebook: would post Reel to Page {c['page_name']!r} with the AI label: {caption!r}")
        return 0
    video = (day / "clip.mp4").read_bytes()
    start = _call("POST", f"{GRAPH}/{c['page_id']}/video_reels", c["token"], data={"upload_phase": "start"})
    if "video_id" not in start or "upload_url" not in start:
        log(f"facebook: start failed {start}")
        return 3
    up = _call("POST", start["upload_url"], c["token"], body=video,
               headers={"offset": "0", "file_size": str(len(video))}, timeout=300)
    if "error" in up or up.get("success") is False:
        log(f"facebook: upload failed {up}")
        return 3
    fin = _call("POST", f"{GRAPH}/{c['page_id']}/video_reels", c["token"], data={
        "upload_phase": "finish", "video_id": start["video_id"], "video_state": "PUBLISHED",
        "description": caption, "is_ai_generated": "true"})
    if "error" in fin or fin.get("success") is False:
        log(f"facebook: finish failed {fin}")
        return 3
    log(f"facebook: posted reel {start['video_id']}")
    return 0
