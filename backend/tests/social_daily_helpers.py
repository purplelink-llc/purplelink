"""Fakes for the daily pipeline tests: a scripted HTTP that fails on any unscripted URL (no network, ever), a site
fixture, and an environment with every private path redirected into tmp_path."""
from __future__ import annotations

import json
import re

import pytest

from social_helpers import PNG, env  # noqa: F401
from socialpost import config as cfgmod
from socialpost.daily import lib219

Response = lib219.Response

SITEMAP = """<urlset>
<url><loc>https://purplelink.llc/guides/new-guide/</loc><lastmod>2026-10-17</lastmod></url>
<url><loc>https://purplelink.llc/guides/old-guide/</loc><lastmod>2026-10-17</lastmod></url>
<url><loc>https://purplelink.llc/tools/word-counter/</loc><lastmod>2026-10-17</lastmod></url>
<url><loc>https://purplelink.llc/blog/digest/</loc><lastmod>2026-10-17</lastmod></url>
</urlset>"""


# The live llms.txt. The default fixture lists only a free app (no paid app, so no app candidate); a test that wants
# app pages routes LLMS_PAID and APP_SITEMAP over it (see test_social_daily_units.py).
LLMS_FREE = """# Purplelink LLC

### BatteryMeter (macOS)
- **Pricing:** Free. One download, no email, no account, no trial and no license key.
- **Download:** https://purplelink.llc/batterymeter/
"""
LLMS_PAID = """# Purplelink LLC

### Legroom (macOS)
- **Platform:** macOS 14 (Sonoma) or later
- **Pricing:** Free 7-day trial, then $9.99 once to keep. A license key unlocks the rest.
- **Trial and purchase:** https://purplelink.llc/legroom/

### Lenses (macOS)
- **Pricing:** $4.99 once, with a free 7-day trial in the same download and then a license key.
- **Purchase:** https://purplelink.llc/lenses/

### Lenscrib (macOS)
- **Pricing:** $19.99 once, with a free 7-day trial in the same download.
- **Trial and purchase:** https://purplelink.llc/lenscrib/

### Vitae (macOS)
- **Pricing:** Free. Optional Vitae Plus subscription, $2.99/month or $23.99/year with a 7-day free trial.
- **Download:** https://purplelink.llc/vitae/

### Mac Suite (macOS bundle)
- **Pricing:** $99.99 once. 14-day refund.
- **Page:** https://purplelink.llc/suite/

### Binnacle (macOS)
- **Pricing:** Planned at about $49 per year with a 14-day trial; not final.
- **Waitlist:** https://purplelink.llc/binnacle/
"""
def page(title, desc, image="https://purplelink.llc/assets/og/cards/x.png", alt=""):
    alt_tag = f'<meta property="og:image:alt" content="{alt}">' if alt else ""
    return (f'<html><head><meta property="og:title" content="{title} | Purplelink LLC">'
            f'<meta name="description" content="{desc}"><meta property="og:image" content="{image}">{alt_tag}'
            f'</head><body><h1>{title}</h1></body></html>')


def product(app, name, version):
    ld = json.dumps({"@type": "SoftwareApplication", "name": name, "softwareVersion": version,
                     "offers": {"@type": "Offer", "price": "9.99"}})
    return f'<script type="application/ld+json">{ld}</script><meta property="og:image" content="https://purplelink.llc/assets/og/{app}.png">'


CHANGELOG = """<div class="changelog-entry">
        <span class="changelog-date">October 19, 2026</span>
        <div class="changelog-content">
          <h2>Panely 1.1.0</h2>
          <p>The list of open windows can show a picture of each one, so two windows of one app are easy to tell apart. Snapped windows now resize together.</p>
        </div>
      </div>
<div class="changelog-entry">
        <span class="changelog-date">September 2, 2026</span>
        <div class="changelog-content">
          <h2>Legroom 1.0.0</h2>
          <p>The first release of Legroom, which lists what is using the space on a startup disk in plain words.</p>
        </div>
      </div>
</main>"""


class FakeHttp:
    """routes: [(method, regex, reply)]. reply is a Response, a dict (JSON 200), bytes (200) or callable(call)."""

    def __init__(self):
        self.routes, self.calls = [], []

    def on(self, method, pattern, reply):
        self.routes.insert(0, (method, re.compile(pattern), reply))
        return self

    def request(self, method, url, headers=None, follow=True, **kw):
        call = {"method": method, "url": url, "headers": headers or {}}
        self.calls.append(call)
        for m, pat, reply in self.routes:
            if m == method and pat.search(url):
                if callable(reply):
                    reply = reply(call)
                if isinstance(reply, dict):
                    return Response(200, json.dumps(reply).encode(), url=url)
                if isinstance(reply, (bytes, str)):
                    return Response(200, reply.encode() if isinstance(reply, str) else reply, url=url)
                return reply
        raise AssertionError(f"unexpected request {method} {url}: tests never touch the network")

    def posted(self):
        return [c for c in self.calls if c["method"] not in ("GET", "HEAD")]


def with_apps(h: FakeHttp) -> FakeHttp:
    """Make the live site list three paid apps (Legroom, Lenses, Lenscrib) in llms.txt and the sitemap, each with a
    real product page (title and meta description)."""
    extra = "".join(f"<url><loc>https://purplelink.llc/{s}/</loc></url>\n" for s in ("legroom", "lenses", "lenscrib", "vitae"))
    h.on("GET", r"/sitemap\.xml$", SITEMAP.replace("</urlset>", extra + "</urlset>"))
    h.on("GET", r"/llms\.txt$", LLMS_PAID)
    h.on("GET", r"/legroom/$", page("Legroom - Free Disk Space and Cleanup for Mac",
         "A Mac menu-bar app that shows free disk space, warns before it fills, and cleans folders and caches you choose "
         "after you approve a preview. Free 7 days."))
    h.on("GET", r"/lenses/$", page("Lenses - Set Up AR Glasses on Your Mac",
         "Lenses is a Mac menu-bar app for AR glasses. Plug them in and it applies a profile: sharp display, 120 Hz, "
         "night tint. 7-day trial, then $4.99."))
    h.on("GET", r"/lenscrib/$", page("Lenscrib - Titles, Descriptions and Keywords for Stock Photos, on Your Mac",
         "A Mac app for stock photographers. A vision model on your Mac drafts titles, descriptions and keywords, fits "
         "them to each agency and writes them into the file."))
    return h


def site(h: FakeHttp | None = None, panely="1.1.0") -> FakeHttp:
    """A live site with one fresh release (Panely), one new guide, an old guide and a tool."""
    h = h or FakeHttp()
    h.on("GET", r"/sitemap\.xml$", SITEMAP)
    h.on("GET", r"/llms\.txt$", LLMS_FREE)
    h.on("GET", r"/changelog/$", CHANGELOG)
    from socialpost.daily.lib219 import events
    for app, path in events.PRODUCTS.items():
        name = app.replace("-", " ").title()
        v = panely if app == "panely" else "1.0.0"
        h.on("GET", rf"^https://purplelink\.llc{re.escape(path)}$", product(app, name, v))
    h.on("GET", r"/guides/new-guide/$", page("Check a manuscript before you submit it",
         "A step by step walkthrough of checking a manuscript for leaks before submission. It takes about ten minutes."))
    h.on("GET", r"/guides/old-guide/$", page("An older guide", "A plain guide that has been live for a long while now."))
    h.on("GET", r"/tools/word-counter/$", page("Word counter", "Counts the words in a manuscript without leaving the page."))
    h.on("GET", r"/assets/og/", PNG + b"\x01" * 200)
    h.on("GET", r"/social-media/0{40}\.png$", Response(404, b"Not found", {"Content-Type": "text/plain; charset=utf-8"}))
    return h


@pytest.fixture
def denv(env, tmp_path, monkeypatch):
    """The social env plus the daily pipeline's private paths, all inside tmp_path. Config enables all four platforms
    with the real expected identities so the pipeline's platform filter works."""
    # The tests pass the pipeline a fixed clock on 2026-10-20, but approval and posting check staleness against
    # items.now(). Pin that clock too (just after every test time, within the 48-hour stale window), or the suite
    # fails once the real date is more than 48 hours past 2026-10-20 (it did on 2026-10-22).
    import datetime as _dt
    from socialpost import engine as _engine, items as _items
    _frozen = _dt.datetime(2026, 10, 21, 2, 0, tzinfo=_dt.timezone.utc)
    monkeypatch.setattr(_items, "now", lambda: _frozen)
    monkeypatch.setattr(_engine, "now", lambda: _frozen)
    monkeypatch.setenv("PL_SOCIAL_DAILY_CONFIG", str(tmp_path / "social-daily.json"))
    monkeypatch.setenv("PL_SOCIAL_METRICS", str(tmp_path / "metrics.json"))
    tenv = tmp_path / "traffic.env"
    tenv.write_text("PURPLELINK_STATS_TOKEN=test-token-123\n")
    monkeypatch.setenv("PL_TRAFFIC_ENV", str(tenv))
    briefs = tmp_path / "briefs"
    briefs.mkdir()
    monkeypatch.setenv("PL_GROWTH_BRIEFS", str(briefs))
    cfg = cfgmod.load()
    for p in ("linkedin", "bluesky", "threads", "mastodon"):
        cfg["platforms"][p]["enabled"] = True
    cfg["platforms"]["mastodon"]["instance"] = "https://mastodon.example"
    cfg["platforms"]["mastodon"]["expected"] = {"acct": "purplelink_llc@mastodon.example"}
    env.cfg = cfg
    env.briefs = briefs
    return env
