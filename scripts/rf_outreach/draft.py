"""LLM-free drafts: one template, two checkable facts from data, own checks, then the guard's copy lint.

An LLM step is not part of this build. If one is ever added it must be off by default and must pass the same checks."""
import datetime as dt
import re

from . import config, guard, parse

BANNED_WORDS = [
    "game-changer", "game changer", "revolutionize", "revolutionary", "cutting-edge", "cutting edge", "unlock the power",
    "supercharge", "seamless", "leverage", "delve", "elevate your", "take your", "next level", "unleash", "empower",
    "look no further", "dive into", "tapestry", "hand-drawn", "hand-painted", "pixel art", "full controller support",
    "steam deck verified", "leaderboard", "multiplayer", "raids", "cozy", "wholesome", "balanced", "i watched",
    "i came across", "i enjoyed", "i loved", "great channel", "big fan", "huge fan", "amazing", "love your",
]
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐⬆✅❌]")
STEAM_RE = re.compile(re.escape(config.STEAM_URL) + r"\?utm_source=[a-z0-9\-]+&utm_campaign=[a-z0-9\-]+&utm_content=" +
                      re.escape(config.UTM_PREFIX) + r"[a-z0-9\-]+")
URL_FIND_RE = re.compile(r"(?:https?://|www\.)[^\s]+", re.I)


def slug(handle: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", handle.lower()).strip("-")
    return s[:40] or "creator"


def utm_content(handle: str, followup: bool = False) -> str:
    return config.UTM_PREFIX + slug(handle) + ("-fu" if followup else "")


def steam_link(content: str) -> str:
    return f"{config.STEAM_URL}?utm_source={config.UTM_SOURCE}&utm_campaign={config.UTM_CAMPAIGN}&utm_content={content}"


def fmt_date(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def clean_title(t: str) -> str:
    t = t.replace("\\", "").replace('"', "'").replace("!", "").replace("\u2014", "-").replace("\u2013", "-").strip()
    return t if len(t) <= 80 else t[:77].rstrip() + "..."


def _fact(s, first: bool):
    d = fmt_date(s["date"])
    src = s["url"] or f"listed {s['date']}"
    if s["kind"] == "video":
        t = clean_title(s["title"])
        return (f'Your video "{t}" went up on {d}.' if first else f'Before that there was "{t}" on {d}.'), src
    t = clean_title(s["title"])
    return (f"You posted about {t} on {d}." if first else f"Before that you posted about {t} on {d}."), src


def pick_facts(signals: list):
    """Two checkable facts. Each is (sentence, evidence_url_or_note). Returns [] when fewer than two exist.
    Preferred: the two most recent dated items. A quoted title is a video title; an unquoted one is a topic named in the
    research list, so the sentence says the creator posted about it rather than quoting a title that may not be real.
    Fallback second fact: comparable games named in the titles of their other listed items."""
    vids = sorted([s for s in signals if s["date"] and s["kind"] in ("video", "topic")], key=lambda s: s["date"], reverse=True)
    if not vids:
        return []
    a = vids[0]
    f1 = _fact(a, True)
    gap = (dt.date.fromisoformat(a["date"]) - dt.date.fromisoformat(vids[1]["date"])).days if len(vids) >= 2 else 999
    if len(vids) >= 2 and vids[1]["title"] != a["title"] and gap <= 120:
        return [f1, _fact(vids[1], False)]
    named = parse.comparable_games(" ".join(s["title"] for s in vids[1:]))
    gs = [("XCOM" if g in ("xcom", "x-com") else "MENACE" if g == "menace" else g.title()) for g in named if g not in a["title"].lower()][:2]
    if gs:
        return [f1, (f"The channel has also covered {' and '.join(gs)}.", "named in the research list's coverage column")]
    return []


def first_touch(name: str, facts: list, content: str, settings: dict):
    subject = "RubbleFront: a free demo of a turn-based tactics roguelike"
    sender = settings.get("sender_name", "Ben Ampel")
    body = (
        f"Hi {name},\n\n"
        f"The free RubbleFront demo for Mac and Windows is here: {config.DEMO_URL}\n\n"
        f"{facts[0][0]} {facts[1][0]}\n\n"
        "RubbleFront is a turn-based tactics roguelike I make alone. Every shot shows its real hit chance, and cover breaks. "
        "The art is AI-generated, and the Steam page says so in full.\n\n"
        f"Steam page ($4.99): {steam_link(content)}\n\n"
        "No reply needed.\n\n"
        f"{sender}\n{config.POSTAL}\n"
        'If you would rather not hear from me, reply "no" and I will not write again.\n'
    )
    if settings.get("ea_date_public"):
        body = body.replace("Steam page ($4.99)", "Early Access starts January 12, 2027. Steam page ($4.99)")
    return subject, body


def follow_up(name: str, note: str, content: str, original_subject: str, settings: dict):
    sender = settings.get("sender_name", "Ben Ampel")
    body = (
        f"Hi {name},\n\n"
        f"One follow-up, then I will leave it. {note.strip()}\n\n"
        f"The demo is still free: {config.DEMO_URL}\n\n"
        f"{sender}\n{config.POSTAL}\n"
        'If you would rather not hear from me, reply "no" and I will not write again.\n'
    )
    return "Re: " + original_subject, body


def own_checks(body: str, first: bool = True) -> list:
    """Checks that do not need the guard. Returns problem strings."""
    p = []
    n = len(re.findall(r"\S+", body))
    if n >= config.WORD_CAP:
        p.append(f"{n} words (cap under {config.WORD_CAP})")
    urls = [u.rstrip(".,;)") for u in URL_FIND_RE.findall(body)]
    allowed_steam = [u for u in urls if STEAM_RE.fullmatch(u)]
    others = [u for u in urls if u != config.DEMO_URL and u not in allowed_steam]
    if others:
        p.append("link not allowed: " + others[0])
    if urls.count(config.DEMO_URL) != 1:
        p.append("demo link must appear exactly once")
    if first and len(allowed_steam) != 1:
        p.append("exactly one tagged Steam link required")
    if not first and allowed_steam:
        p.append("follow-up carries no Steam link")
    if urls and urls[0] != config.DEMO_URL:
        p.append("demo link must come first")
    if "—" in body or "–" in body:
        p.append("dash character")
    if "!" in body:
        p.append("exclamation mark")
    if EMOJI_RE.search(body):
        p.append("emoji")
    low = body.lower()
    for w in BANNED_WORDS:
        if w in low:
            p.append(f"banned phrase: {w}")
    if config.POSTAL not in body:
        p.append("postal address missing")
    if not re.search(r'reply "no"', body):
        p.append("opt-out line missing")
    return p


def mask_links(body: str) -> str:
    """Hide the demo link and the one tagged Steam link from the guard's link rule. Any other link stays visible,
    so the guard still rejects it."""
    t = body.replace(config.DEMO_URL, "LINKMASK")
    return STEAM_RE.sub("LINKMASK", t)


def guard_check(subject: str, body: str, followup: bool = False) -> list:
    return guard.lint(f"Subject: {subject}\n\n{mask_links(body)}", follow_up=followup)
