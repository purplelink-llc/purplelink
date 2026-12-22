#!/usr/bin/env python3
"""Stamp one honest bundle line under the buy buttons of each Mac-app product page
(buyer revenue program, piece 7, docs/designs/buyer-revenue-program.md).

Every app page gets the same line. It says that a bundle saves money and links to the chooser, which shows the exact
price. It states no percent (Ben 2026-12-21): the tiers are 20% for two and 30% for three or more, but a bundle never costs
less than its most expensive app, so 9 of the 55 pairs and 11 of the 165 triples save less. It states no dollar figure
either (site-tests/test_intl_advertise.py allows catalog prices alone on these pages). No deadline, no countdown, no
"limited" wording. The "pairs well with" line below it does state percents, read from site/suite/bundle.js
(BUNDLE_PERCENT), which a test keeps equal to the server's netlify/lib/bundles.mjs.

The line sits between the bundle-nudge markers, after the last line that belongs to the buy buttons (the
send-to-mac block, else the .buy-suite sentence, else the .buy-assurance line, else the app-hero-actions div).
A page that carries the HERE marker gets both lines right after the marker instead, so it can keep its hero to the
buy buttons alone (ModernTex since 2026-12-17: the lines sit in its "With other Purplelink apps" section).

  python3 scripts/apply_bundle_nudge.py           # rewrite in place
  python3 scripts/apply_bundle_nudge.py --check   # exit 1 if any page is out of date
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
BUNDLE_JS = SITE / "suite" / "bundle.js"
START = "<!-- bundle-nudge:start -->"
HERE = "<!-- bundle-lines:here -->"
END = "<!-- bundle-nudge:end -->"

# page slug -> part key (every app page in the Suite)
PAGES = {
    "moderntex": "moderntex",
    "outbound-veil": "outbound-veil",
    "legroom": "legroom",
    "keyfeel": "keyfeel",
    "tapefolio": "tapefolio",
    "panely": "panely",
    "summonly": "summonly",
    "nee": "nee",
    "lenses": "lenses",
}

# The named sets on /products/ (site/products/shop.js SETS; a test keeps the two equal) and the sets each app page
# points to. Lenscrib is not a bundle part, so it has no line. Legroom, Née and Lenses are in no set of their own and
# point to the Mac desk set.
PAIRS_START = "<!-- pairs-well:start -->"
PAIRS_END = "<!-- pairs-well:end -->"
SETS = {
    "academic": ("Academic set", ["moderntex", "modernpaper", "tapefolio"]),
    "desk": ("Mac desk set", ["panely", "summonly", "keyfeel"]),
    "private-ai": ("Private AI set", ["outbound-veil", "tapefolio"]),
}
NAMES = {"moderntex": "ModernTex", "modernpaper": "ModernPaper", "tapefolio": "Tapefolio", "panely": "Panely",
         "summonly": "Summonly", "keyfeel": "Keyfeel", "outbound-veil": "Outbound Veil"}
PAIRS = {
    "moderntex": ["academic"], "modernpaper": ["academic"], "tapefolio": ["academic", "private-ai"],
    "outbound-veil": ["private-ai"], "panely": ["desk"], "summonly": ["desk"], "keyfeel": ["desk"],
    "legroom": ["desk"], "nee": ["desk"], "lenses": ["desk"],
}


def _js_object(src: str, name: str) -> dict:
    m = re.search(name + r"\s*=\s*(\{[^}]*\})", src)
    if not m:
        raise SystemExit(f"{BUNDLE_JS.name}: no {name}")
    return json.loads(re.sub(r"([{,]\s*)([A-Za-z0-9_-]+)\s*:", r'\1"\2":', m.group(1).replace("'", '"')))


def percents() -> dict:
    """{"2": 20, "3": 30, "4": 30}, read from BUNDLE_PERCENT in bundle.js."""
    return _js_object(BUNDLE_JS.read_text(encoding="utf-8"), "BUNDLE_PERCENT")


def link(slug: str) -> str:
    return ("/suite/?utm_source=purplelink&amp;utm_medium=product-page&amp;utm_campaign=bundle-nudge"
            f"&amp;utm_content={slug}#bundle")


def sentence() -> str:
    """The plain text of the line, the same for every page. It names no percent: a bundle never costs less than its most
    expensive app, so some pairs and triples save less than the tier says. The chooser shows the exact price."""
    return "Save when you buy both this and another Mac Suite app, or any three or more."


def markup(slug: str, text: str) -> str:
    return (f'{START}<p class="buy-bundle">{html.escape(text, quote=False)} '
            f'<a href="{link(slug)}">Choose the apps</a>.</p>{END}')


def _names(slugs: list[str]) -> str:
    n = [NAMES[x] for x in slugs]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]


def pairs_markup(slug: str, tiers: dict) -> str:
    """One paragraph: which set this app belongs in (or, for an app in none, the desk set) and the percent off."""
    parts = []
    for i, key in enumerate(PAIRS[slug]):
        label, members = SETS[key]
        n = len(members)
        pct = tiers[str(n)]
        others = [m for m in members if m != slug]
        href = (f"/products/?set={key}&amp;utm_source=purplelink&amp;utm_medium=product-page"
                f"&amp;utm_campaign=pairs-well&amp;utm_content={slug}-{key}")
        a = (f'<a href="{href}" data-track="home_cta" data-track-meta="pairs-{slug}-{key}">{label}</a>')
        how = "both" if n == 2 else "all three"
        if slug in members:
            parts.append(f"{_names(others)} in the {a}, {pct}% off {how}")
        else:
            parts.append(f"the {a}: {_names(members)}, {pct}% off {how}")
    text = "Pairs well with " + ", or with ".join(parts) + "."
    return f'{PAIRS_START}<p class="buy-bundle">{text}</p>{PAIRS_END}'


BLOCK = re.compile(r"[ \t]*" + re.escape(START) + r".*?" + re.escape(END) + r"\n", re.S)
ACTIONS = re.compile(r'<div class="app-hero-actions"[^>]*>.*?</div>\n', re.S)
AFTER = [
    re.compile(r"<!-- send-to-mac:end -->\n"),
    re.compile(r'<p class="buy-suite">.*?</p>\n', re.S),
    re.compile(r'<p class="buy-assurance">.*?</p>\n', re.S),
]


PAIRS_BLOCK = re.compile(r"[ \t]*" + re.escape(PAIRS_START) + r".*?" + re.escape(PAIRS_END) + r"\n", re.S)
STATUS = re.compile(r'[ \t]*<p class="tool-status" id="checkout-status"[^>]*></p>\n')


def render(text: str, slug: str, line: str | None, rel: str, tiers: dict | None = None) -> str:
    text = BLOCK.sub("", text, count=1)
    text = PAIRS_BLOCK.sub("", text, count=1)
    if line is None:
        return text
    here = re.search(r"([ \t]*)" + re.escape(HERE) + r"\n", text)
    if here:
        pad = here.group(1)
        out = pad + markup(slug, line) + "\n" if slug in PAGES else ""
        if tiers and slug in PAIRS:
            out += pad + pairs_markup(slug, tiers) + "\n"
        return text[: here.end()] + out + text[here.end():]
    actions = ACTIONS.search(text)
    if not actions:
        raise SystemExit(f"{rel}: no app-hero-actions div")
    anchor = actions
    if slug not in PAGES:
        st = STATUS.match(text, actions.end())
        if st:
            anchor = st
    for pat in AFTER if slug in PAGES else []:
        m = pat.search(text, actions.end())
        if m and m.start() - actions.end() < 3000:
            anchor = m
            break
    out = "        " + markup(slug, line) + "\n" if slug in PAGES else ""
    if tiers and slug in PAIRS:
        out += "        " + pairs_markup(slug, tiers) + "\n"
    return text[: anchor.end()] + out + text[anchor.end():]


def main(argv: list[str]) -> int:
    check = "--check" in argv
    tiers = percents()
    line = sentence()
    stale = []
    for slug in dict.fromkeys([*PAGES, *PAIRS]):
        path = SITE / slug / "index.html"
        rel = str(path.relative_to(ROOT))
        old = path.read_text(encoding="utf-8")
        new = render(old, slug, line, rel, tiers)
        if new != old:
            stale.append(rel)
            if not check:
                path.write_text(new, encoding="utf-8")
    if check and stale:
        print("bundle nudge out of date (run python3 scripts/apply_bundle_nudge.py):\n  " + "\n  ".join(stale))
        return 1
    if not check:
        print(f"updated {len(stale)} page(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
