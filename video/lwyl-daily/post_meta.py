"""Instagram Reel and Facebook Page Reel legs of the Lift While You Lose daily video (Ben's yes, 2026-12-06).

Copied from video/rf-daily/post_meta.py (RubbleFront keeps its own copy and config).

    python3 video/lwyl-daily/post_meta.py --mp4 FILE --caption-file FILE [--platform instagram|facebook|both] [--dry-run]

Exit 0 = every requested leg posted (or would, with --dry-run); 2 = a leg blocked (no config, identity mismatch); 3 = Meta refused.

Both go through the Lift While You Lose Facebook Page's own token (graph.facebook.com), stored with the pinned ids in
~/.purplelink/lwyl/meta-page.json (mode 600) by meta_install.py. Fail closed:

- no meta-page.json, or no Instagram account linked to the Page   -> that leg blocks
- the live Page name or Instagram username does not match the pins,
  or does not contain "liftwhileyoulose" (spaces ignored)                                -> that leg blocks (never another brand's account)
- every Reel is sent with is_ai_generated=true (Meta's AI label; Instagram container and Facebook video_reels finish)

Facebook takes the video as bytes. Instagram fetches it from the company's own video bucket (backend/socialpost/media.py,
the host the social poster uses), and the copy is deleted as soon as the container is ready: since 2026-12-28 Meta cuts a
direct upload off after about 31 seconds, which a Reel over about 40 seconds does not beat. Without a video host
the direct upload is still tried. The token is never printed.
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
CONFIG = Path.home() / ".purplelink" / "lwyl" / "meta-page.json"
BRAND = "liftwhileyoulose"
SOCIAL_CONFIG = Path.home() / ".config" / "purplelink" / "social.json"


def log(msg: str) -> None:
    print(f"[lwyl] {msg}", flush=True)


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
        log(f"BLOCK: no {CONFIG}; Ben runs video/lwyl-daily/meta_install.py once")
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
        return "no Instagram account linked to the Lift While You Lose Page (link it in Meta Business Suite, rerun meta_install.py)"
    r = _call("GET", f"{GRAPH}/{c['ig_user_id']}?fields=username", tok)
    user = str(r.get("username", ""))
    if "error" in r:
        return f"Instagram lookup failed: {r['error']}"
    if user != c.get("ig_username") or BRAND not in user.lower().replace(" ", "").replace("_", "").replace(".", ""):
        return f"Instagram account is {user!r}, pinned {c.get('ig_username')!r}"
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


def _wait_ig(c: dict, cid: str, direct: bool, tries: int = 60, pause: float = 5) -> str | None:
    # Meta answers "Invalid parameter" to video_status on a container made from a video_url.
    fields = "status_code,status" + (",video_status" if direct else "")
    broken = 0
    for _ in range(tries):
        s = _call("GET", f"{GRAPH}/{cid}?fields={fields}", c["token"])
        code = s.get("status_code")
        if code == "FINISHED":
            return None
        # A cut-off upload can leave status_code at IN_PROGRESS for good; only video_status says it failed. Some of
        # these still finish, so give up only after a minute of it.
        cut = (s.get("video_status") or {}).get("uploading_phase", {}).get("status") == "error"
        broken = broken + 1 if cut else 0
        if code == "ERROR" or "error" in s or broken >= 12:
            return str(s)
        time.sleep(pause)
    return "container not FINISHED in time"


def post_instagram(mp4: Path, caption: str, dry: bool) -> int:
    if not caption:
        log("BLOCK: empty caption")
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
    hosted = host_video(mp4)
    source = {"video_url": hosted[0]} if hosted else {"upload_type": "resumable"}
    try:
        r = _call("POST", f"{GRAPH}/{c['ig_user_id']}/media", c["token"], data={
            "media_type": "REELS", **source, "caption": caption,
            "share_to_feed": "true", "is_ai_generated": "true"})
        if "id" not in r:
            log(f"instagram: container failed {r}")
            return 3
        cid = r["id"]
        if not hosted:
            video = mp4.read_bytes()
            up = _call("POST", f"{IG_RUPLOAD}/{cid}", c["token"], body=video,
                       headers={"offset": "0", "file_size": str(len(video))}, timeout=300)
            if "error" in up or up.get("success") is False:
                # rupload can answer 400 ProcessingFailedError while the container still finishes (a 48 s LWYL
                # Reel, 2026-12-20): trust the container status below, not the upload reply.
                log(f"instagram: upload reply {up}; checking the container before giving up")
        err = _wait_ig(c, cid, direct=not hosted)
        if err:
            log(f"instagram: processing failed {err}")
            return 3
    finally:
        if hosted and not hosted[1]():
            log("instagram: the temporary hosted copy was not deleted")
    pub = _call("POST", f"{GRAPH}/{c['ig_user_id']}/media_publish", c["token"], data={"creation_id": cid})
    if "id" not in pub:
        log(f"instagram: publish failed {pub}")
        return 3
    log(f"instagram: posted media {pub['id']}")
    return 0


def post_facebook(mp4: Path, caption: str, dry: bool) -> int:
    if not caption:
        log("BLOCK: empty caption")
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
    video = mp4.read_bytes()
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


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Post one LWYL Short as an Instagram and/or Facebook Reel, with Meta's AI label")
    ap.add_argument("--mp4", required=True, type=Path)
    ap.add_argument("--caption-file", required=True, type=Path)
    ap.add_argument("--platform", choices=["instagram", "facebook", "both"], default="both")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not a.mp4.exists():
        log(f"BLOCK: no video at {a.mp4}")
        return 2
    caption = a.caption_file.read_text().strip()
    if a.platform == "both":  # fail closed: a wrong account on either side means the token is off, so post nowhere
        c = load_config()
        if c is None:  # load_config already logged why
            return 2
        for name in ("instagram", "facebook"):
            why = check_identity(c, name)
            if why:
                log(f"BLOCK ({name}): {why}; nothing posted on either platform")
                return 2
    rc = 0
    for name, fn in (("instagram", post_instagram), ("facebook", post_facebook)):
        if a.platform in (name, "both"):
            r = fn(a.mp4, caption, a.dry_run)
            log(f"{name}: exit {r}")
            rc = max(rc, r)
    return rc


if __name__ == "__main__":
    import sys
    sys.exit(main())
