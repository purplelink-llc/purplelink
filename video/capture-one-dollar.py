#!/usr/bin/env python3
"""Headless screenshot of the live One Dollar page for the live-counter Short.

    python3 capture-one-dollar.py OUT.png [--chrome PATH] [--url URL]

Read-only: it loads the page, waits for the counter, and screenshots the headline and counter card. It never adds ?qa=1,
never clicks a button and never calls the intent action. Prints the clip's height/width ratio on the last line.
Playwright's own browser download is not required: --chrome (or the PLAYWRIGHT_CHROME env var) points at an installed
chrome-headless-shell, for example the one Remotion keeps in node_modules/.remotion.
"""
import os
import re
import sys
from playwright.sync_api import sync_playwright

URL = "https://purplelink.llc/labs/one-dollar/"
W, CLIP_Y, CLIP_H = 430, 110, 470


def main() -> None:
    a = sys.argv[1:]
    if not a or a[0].startswith("--"):
        sys.exit(__doc__)
    out = a[0]
    opt = lambda n, d=None: a[a.index(n) + 1] if n in a else d
    chrome = opt("--chrome", os.environ.get("PLAYWRIGHT_CHROME"))
    url = opt("--url", URL)
    if "qa=1" in url or "?" in url:
        sys.exit("refusing: the capture URL takes no query string (no ?qa=1)")
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        pg = b.new_context(viewport={"width": W, "height": 900}, device_scale_factor=3, color_scheme="dark").new_page()
        pg.goto(url, wait_until="load", timeout=60000)
        pg.locator("#d-net").filter(has_text=re.compile(r"\d")).wait_for(timeout=30000)
        pg.wait_for_timeout(2000)
        pg.screenshot(path=out, clip={"x": 0, "y": CLIP_Y, "width": W, "height": CLIP_H})
        b.close()
    print(CLIP_H / W)


if __name__ == "__main__":
    main()
