"""What the site says about Vitae's network use and its acceptance rates matches the app (checked against 1.17.0, 2026-12-30).

The app sends anonymous trial counts besides its update check and card fetch, and about 200 of its roughly 13,700
acceptance rates are published figures; the rest are estimates from a venue's CORE rank or Scimago quartile.
"""
import html
import re
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


def text(page: str) -> str:
    raw = (SITE / page).read_text(encoding="utf-8")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", raw)))


def test_vitae_page_names_the_trial_counts_where_it_lists_what_the_app_contacts():
    t = text("vitae/index.html")
    assert "two small requests" not in t
    # Once in the structured data and once on the page.
    assert len(re.findall(r"on its own for three things: the daily update check, [^.]*anonymous trial counts", t)) == 2
    assert t.count("one a day when you open it during the trial") == 2


def test_privacy_page_does_not_leave_the_trial_counts_out_of_the_vitae_paragraphs():
    t = text("privacy/index.html")
    assert "The app contacts purplelink.llc for two things" not in t
    assert "Vitae license key from a purchase or an older" not in t   # a one-time key is never checked with the server
    assert "The only thing we keep is the running count of update downloads" not in t
    assert t.count("Apart from the trial counts, ") >= 2


def test_acceptance_rates_are_not_all_called_published():
    pages = [p for p in SITE.rglob("*.html") if "13,700" in p.read_text(encoding="utf-8")]
    assert len(pages) >= 4
    for page in pages:
        t = text(str(page.relative_to(SITE)))
        assert "published acceptance rates for about 13,700" not in t, page
        for m in re.finditer("13,700", t):
            near = t[m.start():m.start() + 260]
            assert "about 200" in near.lower() and "estimate" in near, (page, near)
