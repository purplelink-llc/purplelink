#!/usr/bin/env python3
"""Pin The Long Diagonal Facebook Page (and its Instagram account, once linked) for the daily Reel. Ben runs this once,
and once more after the Instagram account is linked to the Page.

    python3 video/longdiagonal/meta_install.py           # token from the clipboard, show what it finds, ask, save
    python3 video/longdiagonal/meta_install.py --check   # show what it finds, save nothing

Ben's steps first: in the Graph API Explorer (app Ball Bouncer Poster) generate a User token with pages_show_list,
pages_read_engagement, pages_manage_posts, instagram_basic and instagram_content_publish, choosing The Long Diagonal
Page (and its Instagram account) when Facebook asks; extend it in the Access Token Debugger ("Extend Access Token") and
copy it. The same token can install RubbleFront too (video/rf-daily/meta_install.py) if both Pages are ticked.

It keeps only the one Page whose name contains "Long Diagonal", reads the Instagram account linked to it (none is fine:
Facebook posts start now, Instagram waits), and after a typed yes writes ~/.purplelink/longdiagonal/meta-page.json
(mode 600): {page_id, page_name, ig_user_id, ig_username, token, installed}. The token is never printed.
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
from meta import BRAND, CONFIG, GRAPH, call, squash  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    token = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
    if not token or " " in token:
        print("Clipboard does not hold a token. Copy the extended user token, then run this again.")
        return 2
    r = call("GET", f"{GRAPH}/me/accounts?fields=name,id,access_token,"
                    f"instagram_business_account{{id,username}}&limit=100", token)
    if "error" in r:
        print(f"Meta refused the token: {r['error']}")
        return 2
    allp = r.get("data", [])
    pages = [p for p in allp if BRAND in squash(p.get("name", ""))]
    print(f"Pages the token manages: {len(allp)} (ignored: {', '.join(p.get('name', '?') for p in allp if p not in pages) or 'none'})")
    if len(pages) != 1:
        print(f"Need exactly one Long Diagonal Page, found {len(pages)}. Tick it in the Explorer when asked.")
        return 2
    p = pages[0]
    ig = p.get("instagram_business_account") or {}
    user = ig.get("username")
    print(f"Facebook Page: {p['name']} (id {p['id']})")
    if user and BRAND in squash(user):
        print(f"Instagram: @{user} (id {ig['id']})")
    else:
        print(f"Instagram: {'@' + user + ' is not a Long Diagonal account, ignored' if user else 'none linked'};"
              " Facebook posts start now, Instagram waits until the account is linked and this is run again")
        ig, user = {}, None
    if a.check:
        return 0
    if input("Pin these for The Long Diagonal daily Reel? Type yes: ").strip().lower() != "yes":
        print("Nothing saved.")
        return 1
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"page_id": p["id"], "page_name": p["name"], "ig_user_id": ig.get("id"), "ig_username": user,
                   "token": p["access_token"], "installed": dt.datetime.now().isoformat(timespec="seconds")}, f)
    tmp.replace(CONFIG)
    print(f"Saved {CONFIG}. Check it with: python3 video/longdiagonal/post_daily.py --dry-run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
