"""Facebook Page Reel and Instagram Reel posting for The Long Diagonal (Ben's yes, 2026-12-09: "finish the Facebook
and instagram poster").

Everything goes through The Long Diagonal Facebook Page's own token, stored with the pinned ids in
~/.purplelink/longdiagonal/meta-page.json (mode 600) by meta_install.py. Fail closed:

- no meta-page.json                                              -> both legs block
- the live Page name or Instagram username differs from the pins,
  or does not contain "longdiagonal"                             -> that leg blocks (never another brand's account)
- no Instagram account linked to the Page                        -> the Instagram leg waits (not an error)
- every Reel is sent with is_ai_generated=true: Amy (called Ines until 2026-12-13) is an animated host voiced by ElevenLabs

Facebook takes the video as bytes. Instagram fetches it from the company's own video bucket (backend/socialpost/media.py,
the host the social poster uses), and the copy is deleted as soon as the container is ready: since 2026-12-27 Meta cuts
the direct upload of the longer Shorts (about 50 s) off, as it did for LWYL (video/lwyl-daily/post_meta.py), and polling
those dead containers used up the Meta app's request limit. Without a video host the direct upload is still tried.
The token is never printed.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GRAPH = "https://graph.facebook.com/v23.0"
IG_RUPLOAD = "https://rupload.facebook.com/ig-api-upload/v23.0"
HOME = Path.home() / ".purplelink" / "longdiagonal"
CONFIG = HOME / "meta-page.json"
BRAND = "longdiagonal"
SOCIAL_CONFIG = Path.home() / ".config" / "purplelink" / "social.json"

BLOCK, WAIT, FAIL = 2, 4, 3   # exit codes: blocked by setup, waiting for an account, Meta refused


def log(msg: str) -> None:
    print(f"[longdiagonal-meta] {msg}", flush=True)


def squash(s: str) -> str:
    return s.lower().replace(" ", "").replace("_", "").replace(".", "")


def call(method: str, url: str, token: str, data: dict | None = None, body: bytes | None = None,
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


def load_config(path: Path = CONFIG) -> dict | None:
    if not path.exists():
        log(f"BLOCK: no {path}; Ben runs video/longdiagonal/meta_install.py once")
        return None
    c = json.loads(path.read_text())
    if not c.get("token") or not c.get("page_id"):
        log(f"BLOCK: {path} has no Page token or page id")
        return None
    return c


def check_identity(c: dict, platform: str, fetch=call) -> tuple[int, str] | None:
    """None when the live account matches the pins, else (exit code, reason)."""
    tok = c["token"]
    if platform == "facebook":
        r = fetch("GET", f"{GRAPH}/{c['page_id']}?fields=name", tok)
        if "error" in r:
            return FAIL, f"Page lookup failed: {r['error']}"
        name = str(r.get("name", ""))
        if name != c.get("page_name") or BRAND not in squash(name):
            return BLOCK, f"Page is {name!r}, pinned {c.get('page_name')!r}"
        return None
    if not c.get("ig_user_id"):
        return WAIT, "no Instagram account linked to the Page yet (link it, then rerun meta_install.py)"
    r = fetch("GET", f"{GRAPH}/{c['ig_user_id']}?fields=username", tok)
    if "error" in r:
        return FAIL, f"Instagram lookup failed: {r['error']}"
    user = str(r.get("username", ""))
    if user != c.get("ig_username") or BRAND not in squash(user):
        return BLOCK, f"Instagram account is {user!r}, pinned {c.get('ig_username')!r}"
    return None


def host_video(mp4: Path):
    """(url, delete) for a temporary public copy, or None when no video host is set up or it does not answer."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
        from socialpost import http, media
        cfg = json.loads(SOCIAL_CONFIG.read_text())
        url, key = media.host_video(cfg, mp4, http.Http())
    except Exception as e:  # any failure here only means the direct upload is used instead
        log(f"instagram: no video host ({type(e).__name__}); using the direct upload")
        return None
    return url, lambda: media.delete_video(cfg, key)


def _wait_ig(c: dict, cid: str, direct: bool, fetch=call, sleep=time.sleep, tries: int = 60,
             pause: float = 5) -> str | None:
    # Meta answers "Invalid parameter" to video_status on a container made from a video_url.
    fields = "status_code,status" + (",video_status" if direct else "")
    broken = 0
    for _ in range(tries):
        s = fetch("GET", f"{GRAPH}/{cid}?fields={fields}", c["token"])
        code = s.get("status_code")
        if code == "FINISHED":
            return None
        # A cut-off upload can leave status_code at IN_PROGRESS for good; only video_status says it failed. Some of
        # these still finish, so give up only after a minute of it.
        cut = (s.get("video_status") or {}).get("uploading_phase", {}).get("status") == "error"
        broken = broken + 1 if cut else 0
        if code == "ERROR" or "error" in s or broken >= 12:
            return str(s)
        sleep(pause)
    return "container not FINISHED in time"


def post_instagram(c: dict, video: Path, caption: str, dry: bool, fetch=call, sleep=time.sleep,
                   host=None) -> tuple[int, str]:
    if dry:
        return 0, f"would post Reel to @{c['ig_username']} with the AI label"
    hosted = (host or host_video)(video)
    source = {"video_url": hosted[0]} if hosted else {"upload_type": "resumable"}
    up, up_bad = {}, False
    try:
        r = fetch("POST", f"{GRAPH}/{c['ig_user_id']}/media", c["token"], data={
            "media_type": "REELS", **source, "caption": caption,
            "share_to_feed": "true", "is_ai_generated": "true"})
        if "id" not in r:
            return FAIL, f"container failed {r}"
        cid = r["id"]
        if not hosted:
            data = video.read_bytes()
            up = fetch("POST", f"{IG_RUPLOAD}/{cid}", c["token"], body=data,
                       headers={"offset": "0", "file_size": str(len(data))}, timeout=300)
            up_bad = "error" in up or up.get("success") is False
        # rupload can answer 400 ProcessingFailedError while the container still finishes (a 48 s LWYL Reel,
        # 2026-12-20): trust the container status below, not the upload reply.
        err = _wait_ig(c, cid, not hosted, fetch, sleep)
        if err:
            return FAIL, (f"upload failed {up}; " if up_bad else "") + f"processing failed {err}"
    finally:
        if hosted and not hosted[1]():
            log("instagram: the temporary hosted copy was not deleted")
    pub = fetch("POST", f"{GRAPH}/{c['ig_user_id']}/media_publish", c["token"], data={"creation_id": cid})
    if "id" not in pub:
        return FAIL, f"publish failed {pub}"
    return 0, pub["id"]


def post_facebook(c: dict, video: Path, caption: str, dry: bool, fetch=call) -> tuple[int, str]:
    if dry:
        return 0, f"would post Reel to Page {c['page_name']!r} with the AI label"
    data = video.read_bytes()
    start = fetch("POST", f"{GRAPH}/{c['page_id']}/video_reels", c["token"], data={"upload_phase": "start"})
    if "video_id" not in start or "upload_url" not in start:
        return FAIL, f"start failed {start}"
    up = fetch("POST", start["upload_url"], c["token"], body=data,
               headers={"offset": "0", "file_size": str(len(data))}, timeout=300)
    if "error" in up or up.get("success") is False:
        return FAIL, f"upload failed {up}"
    fin = fetch("POST", f"{GRAPH}/{c['page_id']}/video_reels", c["token"], data={
        "upload_phase": "finish", "video_id": start["video_id"], "video_state": "PUBLISHED",
        "description": caption, "is_ai_generated": "true"})
    if "error" in fin or fin.get("success") is False:
        return FAIL, f"finish failed {fin}"
    return 0, start["video_id"]
