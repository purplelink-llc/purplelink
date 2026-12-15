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
    return t.strip()


def exact_ok(t: str) -> bool:
    """A title is quoted exactly or not at all: skip any that holds a character the copy rules forbid or a hashtag."""
    return 3 <= len(t.strip()) <= 100 and not re.search(r'["!#\\\u2014\u2013]', t)


def _fact(s, first: bool):
    d = fmt_date(s["date"])
    t = clean_title(s["title"])
    if s["kind"] == "video":
        return (f'Your video "{t}" went up on {d}.' if first else f'Before that there was "{t}" on {d}.'), s["url"]
    return (f"You posted about {t} on {d}." if first else f"Before that you posted about {t} on {d}."), s["url"]


def pick_facts(signals: list, min_facts: int = 2):
    """Two checkable facts, each (sentence, evidence_url). A fact needs an exact date and a URL: approximate dates
    ("about 4 months ago") are stored with no date and never reach a sentence. A quoted title is a video title; an
    unquoted one is a topic named in the research list, so the sentence says the creator posted about it. The two
    items must be within 120 days of each other. Fewer than two returns [] (the row is dropped as too_few_facts)."""
    # The email no longer quotes titles; facts only go in the evidence block. Twitch stream titles are often long or
    # shouted, so the exact-title rule applies only to the two-fact (list and YouTube) path.
    vids = sorted([s for s in signals if s["date"] and s["url"] and s["kind"] in ("video", "topic")
                   and (min_facts == 1 or exact_ok(s["title"]))],
                  key=lambda s: s["date"], reverse=True)
    if len(vids) == 1 and min_facts == 1:
        return [_fact(vids[0], True)]
    if len(vids) < 2:
        return []
    a, b = vids[0], vids[1]
    gap = (dt.date.fromisoformat(a["date"]) - dt.date.fromisoformat(b["date"])).days
    if a["title"] == b["title"] or gap > 120:
        return []
    return [_fact(a, True), _fact(b, False)]


def greeting_name(name: str) -> str:
    n = re.sub(r"\s*\(.*?\)", "", name).strip()
    n = re.sub(r"^The\s+", "", n)
    if len(n) > 6 and n.isupper():   # short ones (XCOM, NL) are real names
        # a shouted handle (LORDJESSIAH1) reads like a mail merge; write it as a name, without trailing digits
        n = re.sub(r"\d+$", "", n).capitalize() or n
    return n or name


# Turn-based tactics games a creator may have played recently. Only these are named in a pitch: naming an RTS or an
# RPG as "close to RubbleFront" would be wrong. Keys are lowercase; values are how the game writes its own name.
TACTICS_GAMES = {
    "menace": "MENACE", "into the breach": "Into the Breach", "xcom": "XCOM", "fire emblem": "Fire Emblem",
    "advance wars": "Advance Wars", "battle brothers": "Battle Brothers", "warhounds": "Warhounds",
    "showgunners": "Showgunners", "tactical breach wizards": "Tactical Breach Wizards", "wildfrost": "Wildfrost",
    "shardpunk": "Shardpunk", "jagged alliance": "Jagged Alliance", "phoenix point": "Phoenix Point",
    "gears tactics": "Gears Tactics", "wartales": "Wartales", "mechabellum": "Mechabellum", "triangle strategy": "Triangle Strategy",
}


def pick_game(signals: list):
    """The tactics game named in the creator's most recent dated video titles, or None. Only verified titles count,
    so the pitch never claims a game the creator has not actually put on the channel."""
    vids = sorted([s for s in signals if s.get("date") and s.get("url") and s.get("kind") == "video"],
                  key=lambda s: s["date"], reverse=True)[:5]
    for s in vids:
        for subject in game_subjects(s["title"]):
            for key, display in TACTICS_GAMES.items():
                if subject.startswith(key) and not subject[len(key):len(key) + 1].isalnum():
                    return display
    return None


def game_subjects(title: str) -> list:
    """The parts of a video title that can name the game it is about. YouTube titles usually put the game after a "|"
    ("Deathball! | Menace | Ep 2"), so every part after the first counts; with no "|", only the start of the title
    counts ("MENACE: Campaign Explained"). A game named inside the first part is a comparison ("Could this be the
    Next XCOM? | End State") and is never read as the subject."""
    parts = [p.strip().lower() for p in title.split("|") if p.strip()]
    return parts[1:] if len(parts) > 1 else parts


def first_touch(name: str, facts: list, content: str, settings: dict, game=None):
    """A short note from one developer to one creator. The two facts stay in the evidence block for Ben's review;
    the email itself names at most one game, and only one the creator has really been playing."""
    subject = "RubbleFront, a turn-based tactics game (free demo)"
    sender = settings.get("sender_name", "Ben Ampel")
    first = sender.split()[0]
    if game:
        fit = f"You've had {game} on the channel lately, so I thought it might be up your alley."
    else:
        fit = "You cover a lot of strategy games, so I thought it might be up your alley."
    if settings.get("ea_date_public"):
        steam = f"It comes out in Early Access on Steam on January 12, 2027, for $4.99: {steam_link(content)}"
    else:
        steam = f"The Steam page is here, $4.99: {steam_link(content)}"
    body = (
        f"Hi {greeting_name(name)},\n\n"
        f"I'm {first}, and I'm making a turn-based tactics game called RubbleFront, mostly on my own. {fit} "
        "You lead a small squad across isometric maps, every shot shows its real hit chance, and most cover can be "
        "shot down to rubble.\n\n"
        f"There's a free demo for Mac and Windows if you want to try it: {config.DEMO_URL}\n\n"
        f"{steam}\n\n"
        "Heads up: the art is AI-generated, and the Steam page says so.\n\n"
        "No need to reply if it's not your thing.\n\n"
        f"{first}\n{config.POSTAL}\n"
        'If you\'d rather I didn\'t write again, reply "no" and I won\'t.\n'
    )
    return subject, body


def follow_up(name: str, note: str, content: str, original_subject: str, settings: dict):
    sender = settings.get("sender_name", "Ben Ampel")
    body = (
        f"Hi {greeting_name(name)},\n\n"
        f"One follow-up, then I will leave it. {note.strip()}\n\n"
        f"The demo is still free: {config.DEMO_URL}\n\n"
        f"{sender}\n{config.POSTAL}\n"
        'If you would rather not hear from me, reply "no" and I will not write again.\n'
    )
    return "Re: " + original_subject, body


def own_checks(body: str, first: bool = True, subject: str = "") -> list:
    """Checks that do not need the guard. Returns problem strings."""
    p = []
    n = len(re.findall(r"\S+", f"Subject: {subject}\n\n{body}" if subject else body))   # the queue counts the Subject line too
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
