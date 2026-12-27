"""Deterministic post text: templates plus the page's own facts. No model, no paid API.

One weekly series, one format per weekday (`weekday_formats` in the config), so each day reads like a regular column:
  this_week     Mon  "This week: ..."      something published in the last seven days
  shipped       Tue  "Shipped: ..."        a release
  how_it_works  Wed  "How it works: ..."   a page with steps or real section headings, those facts first
  numbers       Thu  "By the numbers: ..." a page whose own facts carry a number, that fact first
  lesson        Fri  "Lesson: ..."         a blog post
  plain         any  the plain headline ("<App> 1.2 is out.", "New guide: ...") when the day's format does not fit
When the day's format does not fit the picked page, the page's natural fit is used, then plain (see score.resolve_format).

Voice (CLAUDE.md, .agents/product-marketing.md): calm, plain, specific. No em dashes, no emojis, no buzzwords.
Every sentence of description is copied from the page, never paraphrased, so the vetting gate can check it.
"""
from __future__ import annotations

import re

from ..spec import SPEC
from ..text import measure, utm_link

MAX_SENTENCE_WORDS = 30  # Ben-voice limit for Mastodon text (enforced again in vet.py)
FORMATS = ("this_week", "shipped", "how_it_works", "numbers", "lesson", "plain")

HEADLINE = {
    "release": "{title} is out.",
    "guide": "New guide: {title}",
    "blog": "New on the blog: {title}",
    "tool": "New tool: {title}",
    "video": "New video: {title}",
    "evergreen:guide": "From our guides: {title}",
    "evergreen:tool": "From our tools: {title}",
    "evergreen:blog": "From the blog: {title}",
    "evergreen:app": "From the studio: {title}",
}
# The weekday series: a label in front of the title, on the same line (so a Mastodon line still names the page).
SERIES = {
    "this_week": {"release": "This week: {title} is out.", "other": "This week: {title}"},
    "shipped": {"release": "Shipped: {title}.", "other": "Shipped: {title}"},
    "how_it_works": {"release": "How it works: {title}", "other": "How it works: {title}"},
    "numbers": {"release": "By the numbers: {title}", "other": "By the numbers: {title}"},
    "lesson": {"release": "Lesson: {title}", "other": "Lesson: {title}"},
}
# Mastodon is written as Ben (his `benampel` skill, tutorial register) with no filler: the same first line as the other
# platforms ("<App> <version> is out." or "New guide: <title>"), then the page's own verified sentences (each under 31
# words), then for a release one closing line in plain first-person-neutral voice that states a real fact from the
# product page (the macOS requirement), only when the page says it. No fixed sentence that carries no information.
MASTODON_CLOSING = "It needs {requirement}."
# Fixed phrases the first Mastodon templates used. They carried nothing, so the gate rejects them for good.
FILLER_PHRASES = (
    "i shipped this release this week", "the first changes from the changelog", "are listed here",
    "the page opens with this short summary", "what it covers in these words", "the page describes what it does",
    "this week, and the link below", "still one of the most read pages", "still one of the most used pages",
)

# Wording the fact lines add (sentences built from the page's own headings and step count).
FACT_TEMPLATES = ["It covers {a} and {b}.", "The page lays it out in {steps}.",
                  "It has a free 7-day trial, then {price} once.", "It costs {price} once."]

PRICE_TEMPLATES = FACT_TEMPLATES[2:]

# Every word the templates themselves introduce. The vetting gate lets these through and requires everything else
# that looks like a name or a number to appear in the page's own facts.
TEMPLATE_TEXT = " ".join(list(HEADLINE.values()) + [t for v in SERIES.values() for t in v.values()] + [MASTODON_CLOSING]
                         + FACT_TEMPLATES + ["Link:"])
TEMPLATE_VOCAB = {w.lower() for w in re.findall(r"[A-Za-z]+", TEMPLATE_TEXT)}


class ComposeError(Exception):
    """No wording fits the platform's limit."""


def _key(c) -> str:
    return f"evergreen:{c.page_kind}" if c.kind == "evergreen" else c.kind


def headline(c, facts: dict, fmt: str, platform: str = "") -> str:
    if fmt in SERIES:
        return SERIES[fmt]["release" if c.kind == "release" else "other"].format(title=facts["title"])
    return HEADLINE[_key(c)].format(title=facts["title"])


# Longest a post may be, a little under each platform's limit (LinkedIn is read as a short note).
SOFT_LIMIT = {"linkedin": 600, "bluesky": 300, "threads": 500, "mastodon": 500, "facebook": 600}
# A sentence that leans on the one before it ("Until then ...", "This also ...") is useless on its own.
DEPENDENT = re.compile(r"^(until|then|this|that|these|those|it|they|its|their|each|also|both|however|but|and|so|"
                       r"which|there|here|such|the same|in that|for that|after that)\b", re.I)
BOILERPLATE = ("earlier versions", "download it", "you can download", "check for updates", "install it through")


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", (text or "").strip())
    return [p.strip() for p in parts if len(p.split()) >= 5]


def lower_first(h: str) -> str:
    """'The ORCID export steps' -> 'the ORCID export steps' (a word with another capital, such as ORCID, stays)."""
    first = h.split(" ", 1)[0]
    return h if len(first) > 1 and any(ch.isupper() for ch in first[1:]) else h[:1].lower() + h[1:]


# Headings that are page furniture, not what the page covers: navigation boxes and price or download call-outs
# (2026-10-26 a guide went out as "It covers on this page and ModernTex: $19.99 once, free for 7 days.").
NOT_CONTENT_HEADING = re.compile(r"^\s*(on this page|contents|table of contents|in this (guide|article|post)|"
                                 r"related( guides| reading)?|see also|further reading)\s*$|\$\d", re.I)


def fact_units(facts: dict, platform: str, fmt: str = "") -> list[str]:
    """Verified fact sentences for a post, best first: the page's own description (or, for a release, its changelog
    entry), then a line built from its section headings and one from a step count it states. Boilerplate such as
    'Earlier versions install ... through Check for Updates' is dropped."""
    base = sentences(facts.get("description") or "") or sentences(facts.get("notes") or "")
    base = [s for s in base if not any(b in s.lower() for b in BOILERPLATE) and not DEPENDENT.match(s)][:6]
    units = base[:3]
    # an app page: the price line comes right after what it is (left out when the description already states the price)
    if facts.get("pricing") and facts.get("price") and not any(facts["price"] in u for u in units):
        units.insert(min(1, len(units)), (FACT_TEMPLATES[2] if "trial" in facts["pricing"] else FACT_TEMPLATES[3])
                     .format(price=facts["price"]))
    structure = []
    heads = content_headings(facts)
    if len(heads) >= 2:
        structure.append(FACT_TEMPLATES[0].format(a=lower_first(heads[0]), b=lower_first(heads[1])))
    if facts.get("steps"):
        structure.append(FACT_TEMPLATES[1].format(steps=facts["steps"]))
    units = structure + units if fmt == "how_it_works" else units + structure
    if fmt == "numbers":
        units = [u for u in units if has_number(u, facts)] + [u for u in units if not has_number(u, facts)]
    if platform == "mastodon":
        units = [u for u in units if len(u.split()) <= MAX_SENTENCE_WORDS and "?" not in u]
    return units


def content_headings(facts: dict) -> list[str]:
    return [h for h in facts.get("headings") or [] if not NOT_CONTENT_HEADING.search(h)]


def has_number(unit: str, facts: dict) -> bool:
    """A number the reader can use: the release's own version string does not count."""
    v = facts.get("version") or ""
    return bool(re.search(r"\d", unit.replace(v, "") if v else unit))


def eligible(fmt: str, c, facts: dict, today) -> bool:
    """Does this page fit the format? plain always does."""
    if fmt == "shipped":
        return c.kind == "release"
    if fmt == "this_week":
        return c.kind != "evergreen" and c.published is not None and c.age_days(today) <= 6
    if fmt == "how_it_works":
        return bool(facts.get("steps")) or len(content_headings(facts)) >= 2
    if fmt == "numbers":
        return all(any(has_number(u, facts) for u in fact_units(facts, p)) for p in ("", "mastodon"))
    if fmt == "lesson":
        return c.kind == "blog" or (c.kind == "evergreen" and c.page_kind == "blog")
    return fmt == "plain"


def description_for(facts: dict) -> list[str]:
    return fact_units(facts, "")


def clause(sentence: str) -> str | None:
    """The part of a long sentence before its first colon, as its own sentence (a verbatim prefix), if it is whole."""
    head, sep, _ = sentence.partition(": ")
    return head.rstrip(",;") + "." if sep and len(head.split()) >= 6 else None


def _options(units: list[str], fmt: str, platform: str = "") -> list[list[str]]:
    """Fact lists to try, richest first: up to two facts, then one. When the last sentence is too long, its clause
    before a colon is tried. A `numbers` post only takes lists that still carry a number (see compose_best)."""
    most = 2
    opts = []
    for k in range(min(most, len(units)), 0, -1):
        cut = clause(units[k - 1])
        if cut and len(units[k - 1]) > 220:                   # a long list sentence reads better as its lead clause
            opts.append(units[:k - 1] + [cut])
        opts.append(units[:k])
        if cut and len(units[k - 1]) <= 220:
            opts.append(units[:k - 1] + [cut])
    # An app page's price line is a short fact of its own: when the description leaves no room (Bluesky), it goes out
    # alone rather than the post falling back to the bare title.
    opts += [[u] for u in units if any(u.startswith(t.split("{")[0]) for t in PRICE_TEMPLATES)]
    seen, out = set(), []
    for o in opts:
        if o and tuple(o) not in seen:
            seen.add(tuple(o))
            out.append(o)
    return out


# Mastodon has no ranked feed and search is opt-in, so a public post is found through its hashtags. At most two,
# CamelCase (screen readers read #AcademicChatter as words), from this fixed list only (Ben, oa13, 2026-12-08).
MASTODON_APP_TAGS = {"moderntex": "LaTeX", "penpause": "Privacy", "outbound-veil": "Privacy", "tapefolio": "Transcription",
                     "lenscrib": "StockPhotography", "modernpaper": "PDF", "vitae": "AcademicChatter",
                     "paper-review": "AcademicChatter", "latex-errors": "LaTeX", "legroom": "macOS",
                     "keyfeel": "macOS", "panely": "macOS", "summonly": "macOS", "batterymeter": "macOS",
                     "nee": "macOS"}
MASTODON_TOPIC_TAGS = [
    (r"\blatex\b|bibtex|overleaf|\.tex\b", "LaTeX"),
    (r"manuscript|journal|citation|\bpeer review|\bgrant|\bphd\b|biosketch|\bpaper\b|academic", "AcademicChatter"),
    (r"personal information|\bprivacy\b|anonymi[sz]", "Privacy"),
    (r"stock photo", "StockPhotography"),
    (r"\bmac\b|macos|macbook|menu bar|finder", "macOS"),
]
MASTODON_MAX_TAGS = 2


def mastodon_tags(c, facts: dict) -> list[str]:
    tags = []
    m = re.match(r"https://(?:www\.)?purplelink\.llc/(?:tools/)?([a-z0-9-]+)/", getattr(c, "url", "") or "")
    if m and m.group(1) in MASTODON_APP_TAGS:
        tags.append(MASTODON_APP_TAGS[m.group(1)])
    text = " ".join(str(facts.get(k) or "") for k in ("title", "description", "notes")).lower()
    for pat, tag in MASTODON_TOPIC_TAGS:
        if tag not in tags and re.search(pat, text):
            tags.append(tag)
    return tags[:MASTODON_MAX_TAGS]


def _body(c, facts: dict, fmt: str, platform: str, facts_used: list[str], with_closing: bool = True) -> str:
    head = headline(c, facts, fmt, platform)
    text = " ".join(facts_used)
    if platform in ("linkedin", "facebook"):
        return f"{head}\n\n{text}\n\n{{link}}"
    if platform == "mastodon":
        closing = MASTODON_CLOSING.format(requirement=facts["requirement"]) \
            if c.kind == "release" and facts.get("requirement") and with_closing else ""
        tags = " ".join(f"#{t}" for t in mastodon_tags(c, facts))
        return "\n\n".join(x for x in (head, text, closing, "{link}", tags) if x)
    if head[-1] not in ".?!:":
        head += "."
    return f"{head} {text}\n\n{{link}}"


def render_preview(text: str, platform: str, link: str, campaign: str) -> str:
    return text.replace("{link}", utm_link(link, platform, campaign))


def compose(c, facts: dict, fmt: str, platforms: list[str], campaign: str) -> dict[str, str]:
    """{platform: text with {link}}; raises ComposeError if any platform cannot be served (see compose_best)."""
    out, bad = compose_best(c, facts, fmt, platforms, campaign)
    if bad:
        raise ComposeError("; ".join(bad.values()))
    return out


def title_is_a_fact(c, facts: dict) -> bool:
    """A guide, post, tool or video title says what the page is about; a release title is only 'Name 1.2.3'."""
    return c.kind != "release" and len(facts["title"].split()) >= 5


def compose_best(c, facts: dict, fmt: str, platforms: list[str], campaign: str):
    """({platform: text with {link}}, {platform: why not}). Every post carries at least one verified fact: sentences
    from the page's own description or changelog entry, its headings or a step count it states. When the room is
    too small for any sentence, a guide, post, tool or video may go out as its descriptive title plus the link
    (Mastodon never: its template needs a fact to introduce). The richest wording that fits wins."""
    out, bad = {}, {}
    for p in platforms:
        body, why = _compose_one(c, facts, fmt, p, campaign)
        if body is None and fmt != "plain":          # the day's label does not fit here: the plain headline instead
            body, _ = _compose_one(c, facts, "plain", p, campaign)
        if body is None:
            bad[p] = why
        else:
            out[p] = body
    return out, bad


def _compose_one(c, facts: dict, fmt: str, p: str, campaign: str):
    spec = SPEC[p]
    limit = min(spec["text"], SOFT_LIMIT.get(p, spec["text"]))
    units = fact_units(facts, p, fmt)
    for opt in _options(units, fmt, p):
        if fmt == "numbers" and not any(has_number(u, facts) for u in opt):
            continue
        tries = [_body(c, facts, fmt, p, opt, True), _body(c, facts, fmt, p, opt, False)]
        body = next((b for b in dict.fromkeys(tries)
                     if measure(render_preview(b, p, c.url, campaign), spec["count"]) <= limit), None)
        if body:
            return body, ""
    if p != "mastodon" and fmt != "numbers" and title_is_a_fact(c, facts):
        body = _body(c, facts, fmt, p, [])
        body = body.replace("  ", " ").replace(" \n\n", "\n\n")
        if measure(render_preview(body, p, c.url, campaign), spec["count"]) <= limit:
            return body, ""
    return None, (f"{p}: no verified fact fits within {limit} {spec['count']}" if units else
                  f"{p}: the page gives no verified fact sentence to use")
