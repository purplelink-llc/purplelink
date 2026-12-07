#!/usr/bin/env python3
"""Pin the Lift While You Lose Facebook Page and its Instagram account for the daily video. Ben runs this once.

    python3 video/lwyl-daily/meta_install.py           # token from the clipboard, show what it finds, ask, save
    python3 video/lwyl-daily/meta_install.py --check   # show what it finds, save nothing

Ben's steps first: in the Graph API Explorer (app Ball Bouncer Poster) generate a User token with pages_show_list,
pages_read_engagement, pages_manage_posts, instagram_basic and instagram_content_publish, choosing the Lift While You Lose
Page and the @liftwhileyoulose Instagram account when Facebook asks; extend it in the Access Token Debugger ("Extend Access
Token") and copy it. A Page token taken from a long-lived user token does not expire (Meta limits its data access to
90 days; run this again before then).

It lists the Pages the token manages, keeps only the one whose name contains "Lift While You Lose", reads the Instagram
account linked to it, and after a typed yes writes ~/.purplelink/lwyl/meta-page.json (mode 600):
{page_id, page_name, ig_user_id, ig_username, token, installed}. The token is never printed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from post_meta import BRAND, CONFIG, GRAPH, _call  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    token = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
    if not token or " " in token:
        print("Clipboard does not hold a token. Copy the extended user token, then run this again.")
        return 2
    r = _call("GET", f"{GRAPH}/me/accounts?fields=name,id,access_token,"
                     f"instagram_business_account{{id,username}}&limit=100", token)
    if "error" in r:
        print(f"Meta refused the token: {r['error']}")
        return 2
    pages = [p for p in r.get("data", []) if BRAND in p.get("name", "").lower().replace(" ", "")]
    others = [p.get("name") for p in r.get("data", []) if p not in pages]
    print(f"Pages the token manages: {len(r.get('data', []))} (ignored: {', '.join(others) or 'none'})")
    if len(pages) != 1:
        print(f"Need exactly one Lift While You Lose Page, found {len(pages)}. Create it or include it in the token.")
        return 2
    p = pages[0]
    ig = p.get("instagram_business_account") or {}
    user = ig.get("username")
    print(f"Facebook Page: {p['name']} (id {p['id']})")
    if user and BRAND in user.lower().replace("_", "").replace(".", ""):
        print(f"Instagram: @{user} (id {ig['id']})")
    else:
        print(f"Instagram: {'@' + user + ' is not the LWYL account, ignored' if user else 'none linked'};"
              " the Instagram leg stays blocked until @liftwhileyoulose is linked to this Page")
        ig, user = {}, None
    if a.check:
        return 0
    if input("Pin these for the Lift While You Lose daily video? Type yes: ").strip().lower() != "yes":
        print("Nothing saved.")
        return 1
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"page_id": p["id"], "page_name": p["name"], "ig_user_id": ig.get("id"), "ig_username": user,
                   "token": p["access_token"], "installed": dt.datetime.now().isoformat(timespec="seconds")}, f)
    tmp.replace(CONFIG)
    print(f"Saved {CONFIG}. Check it with: python3 video/lwyl-daily/post_meta.py --mp4 <file> --caption-file <file> --dry-run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
