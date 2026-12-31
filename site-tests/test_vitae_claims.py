"""What the site says about Vitae's network use and its acceptance rates matches the app (checked against 1.17.0, 2026-12-30).

The app sends anonymous trial counts besides its update check and card fetch, and about 200 of its roughly 13,700
acceptance rates are published figures; the rest are estimates from a venue's CORE rank or Scimago quartile.
"""
import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


# The whole approved sentence on each page that gives the size of the rates list. Exact text, because a looser pattern let a
# reversed claim through ("about 200 estimates, the rest published").
SPLIT = "about 13,700 journals and conferences (published for about 200 of them, an estimate from the venue's ranking for the rest)"
RATE_CLAIMS = {
    "vitae/index.html": "Pick target venues from a list of about 13,700 journals and conferences. About 200 have a published acceptance rate; "
                        "the rest show an estimate from the venue's CORE rank or Scimago quartile, marked as an estimate.",
    "guides/best-academic-record-tracking-software/index.html": f"it shows an acceptance rate for {SPLIT}",
    "guides/track-academic-cv-tenure-case/index.html": f"it shows an acceptance rate for {SPLIT}",
    "changelog/index.html": "search about 13,700 venue acceptance rates, about 200 of them published and the rest estimates, by name or abbreviation.",
}


def plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def text(page: str) -> str:
    return plain((SITE / page).read_text(encoding="utf-8"))


class _MainText(HTMLParser):
    """The text a reader sees in <main>: no scripts, styles, templates, comments or elements marked hidden."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    UNSEEN = {"script", "style", "template", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.open: list[tuple[str, bool]] = []      # (tag, is this element unseen)
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.open.append((tag, tag in self.UNSEEN or "hidden" in dict(attrs)))

    def handle_endtag(self, tag):
        for i in range(len(self.open) - 1, -1, -1):
            if self.open[i][0] == tag:
                del self.open[i:]
                return

    def handle_data(self, data):
        if any(t == "main" for t, _ in self.open) and not any(unseen for _, unseen in self.open):
            self.parts.append(data)


def visible_main_text(raw: str) -> str:
    parser = _MainText()
    parser.feed(raw)
    parser.close()
    return re.sub(r"\s+", " ", "".join(parser.parts)).strip()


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
        for part in ("daily update check", "anonymous trial counts", "older Vitae Plus subscription is also renewed",
                     "one-time key is checked on your Mac", "with your IP address", "The Mac App Store copy makes none"):
            assert part in t, part
        assert "card" not in t   # 1.18.0 removed the sidebar card and its daily request
        assert "two small requests" not in t


def test_both_copies_of_the_ads_answer_describe_the_counts_and_the_removed_card():
    for t in faq_answers()["Does Vitae show ads?"]:
        for part in ("Only the copy downloaded from Purplelink sends them, and only until you buy it", "at most one a day each for opening it during the trial",
                     "Version 1.18.0 removed the sidebar card", "In version 1.17.0 and earlier you can hide that card"):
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


def rate_claim_is_right(page: str, raw: str) -> bool:
    """The page shows its approved sentence, and its HTML (metadata and structured data included) mentions 13,700 nowhere else."""
    return RATE_CLAIMS[page] in visible_main_text(raw) and html.unescape(raw).count("13,700") == 1


def test_acceptance_rates_are_not_all_called_published():
    for page in RATE_CLAIMS:
        assert rate_claim_is_right(page, (SITE / page).read_text(encoding="utf-8")), page
    for page in SITE.rglob("*.html"):                  # attributes and structured data included
        assert "published acceptance rates for about 13,700" not in page.read_text(encoding="utf-8"), page


def test_the_rate_check_refuses_the_old_claim_and_reversed_ones():
    for page, claim in RATE_CLAIMS.items():
        shown = f"<main><p>{claim}</p></main>"
        assert rate_claim_is_right(page, shown)
        for unseen in (f'<script type="application/ld+json">{{"text": "{claim}"}}</script><main></main>', f"<main><p hidden>{claim}</p></main>",
                       f"<main><div hidden><p>{claim}</p></div></main>", f"<main><!-- {claim} --></main>",
                       f"<main><template>{claim}</template></main>", f"<main></main><footer>{claim}</footer>"):
            assert not rate_claim_is_right(page, unseen), unseen
        for wrong in ("published acceptance rates for about 13,700 journals and conferences",
                      "a rate for about 13,700 journals (about 200 estimates, and the rest published)",
                      "About 13,700 venues. About 200 have a published estimate. The rest have published rates.",
                      "About 13,700 venues (estimates for about 200 of them, an estimate for each of these, the rest published).",
                      '<meta name="description" content="About 13,700 venues, about 200 estimates and the rest published.">',
                      '<meta name="description" content="About 13&#44;700 venues, about 200 estimates and the rest published.">'):
            assert not rate_claim_is_right(page, f"<main><p>{wrong}</p></main>"), wrong
            assert not rate_claim_is_right(page, f"{shown}{wrong}"), wrong


def test_privacy_page_says_which_copy_makes_which_request():
    t = text("privacy/index.html")
    for part in ("Version 1.17.0 and earlier fetch, at most once a day and unless you hide the card", "Version 1.18.0 has no card and does not fetch it.",
                 "The copy downloaded from this site checks once a day for a newer version",
                 "Until you buy it, that copy sends the trial counts, and it renews a key from an older Vitae Plus subscription if you use one",
                 "The Mac App Store copy does none of these last three; the App Store updates it.",
                 "We keep the trial counts and a running count of update downloads per file and per day."):
        assert part in t, part


def test_the_software_guide_describes_the_trial_and_purchase_not_the_retired_tiers():
    t = text("guides/best-academic-record-tracking-software/index.html")
    for old in ("is a Plus feature", "ORCID check are Plus", "the free tier is the whole record", "version 1.14.0"):
        assert old not in t, old
    assert "If you used Vitae before version 1.16.0 (December 19, 2026), what was free for you stays free." in t
