"""Wording gate for RubbleFront daily posts. Fail closed: any hit blocks the post."""
from __future__ import annotations

import re

BANNED = [
    (r"hand[- ]?(drawn|painted|made art)", "never describe the art as hand-made"),
    (r"pixel[- ]?art", "the art is not pixel art"),
    (r"\bsteam\b", "no Steam mention until the store page is live and approved"),
    (r"wish ?list", "no wishlist ask until the store page is live and approved"),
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
        if m.group(0).lower() != "spring 2027" and "spring 2027" not in text[max(0, m.start() - 7):m.end()].lower():
            errs.append(f"date {m.group(0)!r}: only 'Spring 2027' may appear")
    return errs


if __name__ == "__main__":
    tests = {
        "Free demo, link in bio. Full game Spring 2027.": [],
        "Wishlist on Steam": ["steam", "wishlist"],
        "Out in March 2027": ["date"],
        "hand-drawn tanks": ["hand"],
        "Coming 2026 — soon": ["date", "em"],
    }
    for t, want in tests.items():
        got = lint(t)
        assert bool(got) == bool(want), (t, got)
    print("rf_lint self-test ok")
