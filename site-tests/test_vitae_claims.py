"""What the site says about Vitae's network use and its acceptance rates matches the app (checked against 1.17.0, 2026-12-30).

The app sends anonymous trial counts besides its update check and card fetch, and about 200 of its roughly 13,700
acceptance rates are published figures; the rest are estimates from a venue's CORE rank or Scimago quartile.
"""
import html
import json
import re
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


RATE_PAGES = ("vitae/index.html", "guides/best-academic-record-tracking-software/index.html",
              "guides/track-academic-cv-tenure-case/index.html", "changelog/index.html")
SPLIT = re.compile(r"about 200 (?:have a published|of them(?:, an estimate| published))|published for about 200 of them, an estimate", re.I)


def plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def text(page: str) -> str:
    return plain((SITE / page).read_text(encoding="utf-8"))


def faq_answers() -> dict[str, tuple[str, str]]:
    """{question: (answer in the structured data, answer on the page)} for the Vitae page."""
    raw = (SITE / "vitae/index.html").read_text(encoding="utf-8")
    blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', raw, re.S)]
    nodes = [n for b in blocks for n in (b.get("@graph", [b]) if isinstance(b, dict) else b)]
    data = {q["name"]: plain(q["acceptedAnswer"]["text"]) for n in nodes if n.get("@type") == "FAQPage" for q in n["mainEntity"]}
    page = {plain(q): plain(a) for q, a in re.findall(r"<summary[^>]*>(.*?)</summary>\s*<div class=\"faq-body\">(.*?)</div>", raw, re.S)}
    return {q: (data[q], page[q]) for q in data if q in page}


def test_both_copies_of_the_data_answer_list_everything_the_app_contacts():
    for t in faq_answers()["Where is my data stored?"]:
        for part in ("daily update check", "sidebar card's text", "anonymous trial counts", "older Vitae Plus subscription is also renewed",
                     "one-time key is checked on your Mac", "with your IP address", "The Mac App Store copy fetches the card's text but makes none"):
            assert part in t, part
        assert "two small requests" not in t


def test_both_copies_of_the_ads_answer_describe_the_counts_and_the_card_link():
    for t in faq_answers()["Does Vitae show ads?"]:
        for part in ("Only the download from this page sends them, and only until you buy it", "at most one a day each for opening it during the trial",
                     "The link it opens carries a tag"):
            assert part in t, part
        assert "no click reporting" not in t


def test_the_two_copies_of_each_answer_agree():
    answers = faq_answers()
    for q in ("Where is my data stored?", "Does Vitae show ads?"):
        assert answers[q][0] == answers[q][1], q


def test_privacy_page_does_not_contradict_its_own_trial_count_section():
    t = text("privacy/index.html")
    assert "The app contacts purplelink.llc for two things" not in t
    assert "Vitae license key from a purchase or an older" not in t   # a one-time key is never checked with the server
    assert "the only thing we keep" not in t.lower()
    assert "Apart from the trial counts, which only the download from this site sends, the app contacts purplelink.llc" in t


def rate_claim_is_right(t: str) -> bool:
    """Every mention of the 13,700 venues says about 200 are published and the rest estimates, that way round."""
    found = [t[m.start():m.start() + 220] for m in re.finditer("13,700", t)]
    return bool(found) and all(SPLIT.search(f) and re.search("estimate", f) and not re.search(r"200 (?:of them )?(?:are |have an )?estimate", f) for f in found)


def test_acceptance_rates_are_not_all_called_published():
    for page in RATE_PAGES:
        assert rate_claim_is_right(text(page)), page
    for page in SITE.rglob("*.html"):                  # attributes and structured data included
        assert "published acceptance rates for about 13,700" not in page.read_text(encoding="utf-8"), page


def test_the_rate_check_refuses_the_old_claim_and_a_reversed_one():
    assert not rate_claim_is_right("published acceptance rates for about 13,700 journals and conferences")
    assert not rate_claim_is_right("a rate for about 13,700 journals (about 200 estimates, and the rest published)")
    assert not rate_claim_is_right("a rate for about 13,700 journals (about 200 of them estimates, the rest published)")


def test_the_software_guide_describes_the_trial_and_purchase_not_the_retired_tiers():
    t = text("guides/best-academic-record-tracking-software/index.html")
    for old in ("is a Plus feature", "ORCID check are Plus", "the free tier is the whole record", "version 1.14.0"):
        assert old not in t, old
