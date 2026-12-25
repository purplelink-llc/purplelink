"""Wording gate for RubbleFront daily posts. Fail closed: any hit blocks the post."""
from __future__ import annotations

import re

BANNED = [
    (r"hand[- ]?(drawn|painted|made art)", "never describe the art as hand-made"),
    (r"pixel[- ]?art", "the art is not pixel art"),
    (r"wish ?list|coming soon|coming to steam", "the game is out on Steam since 2026-12-25"),
    (r"#RF\b", "the hashtag is #RubbleFront"),
    (r"—", "no em dashes"),
    (r"\$4\.99|unlock|iphone|\bios\b|app store", "do not mention the iPhone version or its unlock"),
]
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️]")
DATE = re.compile(
    r"\b(19|20)\d\d\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d|"
    r"\b(winter|summer|fall|autumn|spring) \d{4}\b|\bQ[1-4]\b", re.I)


def lint(text: str) -> list[str]:
    errs = [why for pat, why in BANNED if re.search(pat, text, re.I)]
    if EMOJI.search(text):
        errs.append("no emoji")
    for m in DATE.finditer(text):
        errs.append(f"date {m.group(0)!r}: the game is out, so posts carry no dates")
    return errs


if __name__ == "__main__":
    tests = {
        "Free demo, link in bio. Out now on Steam in Early Access.": [],
        "Full game Spring 2027": ["date"],
        "Wishlist on Steam": ["wishlist"],
        "Out in March 2027": ["date"],
        "hand-drawn tanks": ["hand"],
        "Coming 2026 — soon": ["date", "em"],
    }
    for t, want in tests.items():
        got = lint(t)
        assert bool(got) == bool(want), (t, got)
    print("rf_lint self-test ok")
