#!/usr/bin/env python3
"""Publish gate for the daily Lift While You Lose videos (storyboard JSON, see video/lwyl-host/).

    python3 scripts/lwyl_gate.py STORYBOARD.json [--ledger LEDGER.json] [--today YYYY-MM-DD]

Ben approved daily uploads on 2026-12-06 under the launch kit's limits, so this gate is the only review a video gets
after the first three (which stay private). Exit codes: 0 = clean, 1 = FAIL (do not render or upload),
5 = passes but needs Ben's review (an illustration instead of a sourced fact, or a peptide topic): upload private and queue it.

Storyboard fields used: slug, kind (lwyl-short | lwyl-long), title, description, scenes[].narration, meta.cards,
facts[] = {type: "sourced" | "illustration", spoken: "<exact words in the narration>", url (https, sourced only),
fetched (ISO date the page was re-read, at most 3 days old, sourced only), quote (sourced only, the page's own words)}.
Every number the narration speaks must sit inside some fact's `spoken` text. That is the "numbers match the live page" rule
from the kit: the daily task re-reads each page, fills fetched and quote, and this gate refuses anything it cannot trace.
"""
from __future__ import annotations
import datetime as dt, json, re, sys
from pathlib import Path

KINDS = {"lwyl-short", "lwyl-long"}
MAX_CHARS = {"lwyl-short": 650, "lwyl-long": 6000}
DOSE = r"\b(mg|mcg|milligrams?|micrograms?|dos(e|es|ing|age)|units?|taper\w*|titrat\w*|inject\w*|vial|syringe)\b"
SOURCING = r"\b(buy|order|vendors?|discount|coupon|promo|pharmac(y|ies)|compound(ed|ing)?|research chemical|supplier|where to get)\b|\bcode\b"
OUTCOME = (r"\b(melt\w*|burn\w*|shred\w*|guarantee\w*|cure\w*|miracle|transform\w*)\b|before and after|"
           r"\b(lose|lost|drop)\s+\d+\s*(pounds|lbs|kg|kilos)\b|\bin\s+(a\s+)?(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(days?|weeks?)\b")
HYPE = r"\b(game[- ]chang\w*|revolutionary|insane|mind[- ]blow\w*|you won'?t believe|secret trick|supercharg\w*|unleash\w*)\b"
PEPTIDE = r"\b(bpc[- ]?157|tb[- ]?500|retatrutide|tesamorelin|ipamorelin|cjc[- ]?1295|peptides?)\b"
DRUGS_IN_TITLE = r"\b(semaglutide|tirzepatide|ozempic|wegovy|mounjaro|zepbound|retatrutide|bpc)\b"
EMOJI = re.compile(r"[\U0001F300-\U0001FAFF☀-➿⭐✅]")
NUMWORDS = set("two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million percent".split())
NEXT_FLAGS_ONE = {"point", "hundred", "thousand", "percent"}


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9']+|\d[\d,.]*%?", s.lower())


def numbers_in(s: str) -> list[str]:
    w, out = words(s), []
    for i, t in enumerate(w):
        if re.match(r"\d", t) or t in NUMWORDS or (t == "one" and i + 1 < len(w) and w[i + 1] in NEXT_FLAGS_ONE):
            out.append(t)
    return out


def check(sb: dict, ledger: set[str], today: dt.date) -> tuple[list[str], list[str]]:
    bad, review = [], []
    for f in ("slug", "kind", "title", "description", "scenes", "facts"):
        if not sb.get(f):
            bad.append(f"missing field: {f}")
    if bad:
        return bad, review
    kind = sb["kind"]
    if kind not in KINDS:
        bad.append(f"kind {kind!r} not in {sorted(KINDS)}")
    if sb["slug"] in ledger:
        bad.append(f"slug {sb['slug']!r} already published (ledger)")
    narr = [sc.get("narration", "") for sc in sb["scenes"]]
    full = " ".join(narr)
    if len(full) > MAX_CHARS.get(kind, 650):
        bad.append(f"narration is {len(full)} characters, limit {MAX_CHARS.get(kind, 650)}")
    if "not medical advice" not in narr[-1].lower():
        bad.append('last scene must say "not medical advice"')
    if "not medical advice" not in sb["description"].lower().split("\n")[0] and "education, not medical advice" not in sb["description"].lower():
        bad.append("description must carry the education / not medical advice disclosure")
    scard = " ".join(f"{c.get('big','')} {c.get('sub','')}" for c in (sb.get("meta") or {}).get("cards", []))
    alltext = " ".join([sb["title"], sb["description"], full, scard])
    for name, rx in (("dosing", DOSE), ("sourcing", SOURCING), ("outcome claim", OUTCOME), ("hype", HYPE)):
        for m in re.finditer(rx, alltext, re.I):
            bad.append(f"{name} wording: {m.group(0)!r}")
    if EMOJI.search(alltext):
        bad.append("emoji")
    if "—" in alltext:
        bad.append("em dash")
    if re.search(r"[$€£]\s?\d", alltext):
        bad.append("price")
    if re.search(DRUGS_IN_TITLE, sb["title"] + " " + " ".join(re.findall(r"#\w+", sb["description"])), re.I):
        bad.append("drug name in title or hashtags")
    if re.search(PEPTIDE, alltext, re.I):
        review.append("peptide topic: Ben reviews every one of these before it goes public")
    # numbers must be traceable to a fact
    spoken = [f.get("spoken", "").lower() for f in sb["facts"]]
    for i, f in enumerate(sb["facts"]):
        if f.get("type") not in ("sourced", "illustration"):
            bad.append(f"fact {i}: type must be sourced or illustration"); continue
        if not f.get("spoken") or f["spoken"].lower() not in full.lower():
            bad.append(f"fact {i}: `spoken` text is not in the narration")
        if f["type"] == "sourced":
            if not str(f.get("url", "")).startswith("https://"):
                bad.append(f"fact {i}: needs an https url")
            if not f.get("quote"):
                bad.append(f"fact {i}: needs the page's own quote")
            try:
                age = (today - dt.date.fromisoformat(f.get("fetched", ""))).days
                if age < 0 or age > 3:
                    bad.append(f"fact {i}: page was read {age} days ago, re-read it (limit 3)")
            except ValueError:
                bad.append(f"fact {i}: fetched must be an ISO date")
        else:
            review.append(f"illustration, not a sourced fact: {f.get('spoken')!r}")
    for sc_i, n in enumerate(narr):
        for num in numbers_in(n):
            if not any(num in numbers_in(sp) and sp in n.lower() for sp in spoken):
                bad.append(f"scene {sc_i}: number {num!r} is not covered by a fact")
    return bad, review


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__); return 2
    sb = json.loads(Path(argv[0]).read_text())
    led = set(json.loads(Path(argv[argv.index("--ledger") + 1]).read_text())) if "--ledger" in argv else set()
    today = dt.date.fromisoformat(argv[argv.index("--today") + 1]) if "--today" in argv else dt.date.today()
    bad, review = check(sb, led, today)
    for b in bad:
        print("FAIL:", b)
    for r in review:
        print("REVIEW:", r)
    if bad:
        return 1
    print("gate: clean" if not review else "gate: passes, needs Ben's review")
    return 5 if review else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
