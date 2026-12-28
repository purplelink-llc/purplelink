"""Wording Review guard: an edit may change wording, never the facts a reader checks.

Before any suggested rewrite reaches a buyer, the protected tokens of the original sentence and of the rewrite are
compared as multisets. A rewrite that adds, drops or alters any of them is discarded, not shown:

- citations: LaTeX \\cite-family and \\ref-family commands, numeric brackets [3], [3, 5-7], author-year parentheses
  (Smith, 2020), (Smith and Lee, 2020a; Wu et al., 2021)
- math: $...$, \\(...\\), \\[...\\]
- numbers, with their decimal point, comma grouping and a trailing % ("4,210", "0.81", ".05", "94%")
- acronyms and capitalised terms of art written in capitals (LLM, GPT-4, BERT, RoBERTa's caps are kept as RoBERTa)
- quoted text: "...", \u201c...\u201d, ``...''
- URLs
- the counts of negations (not, no, never, without, n't), of up and down words (increased, higher, more /
  decreased, lower, fewer) and of modal verbs (can, may, might, should), so a rewrite cannot flip a finding's
  direction or truth, or turn "can serve as" into a flat "is"
- the count of hedge words (potentially, possibly, likely, suggests, appears, seems, ...), so "potentially leading to"
  cannot become a flat "leading to". A hedge stacked on a modal ("may potentially") is the tell itself and is not
  counted, so "may potentially" may still become "may"
- the count of scope words that mark a list as open (including, such as, e.g., for example, among others, etc.), so
  "an approach including A, B and C" cannot become a closed "A, B and C"
- where a citation sits: a citation that closes the original span must still close the rewrite, and a span that
  ends with a citation may not be split into more sentences. "X, suggesting Y (Smith, 2020)." split either way
  ("X (Smith, 2020). This shows Y." or "X. This shows Y (Smith, 2020).") leaves one claim without its source

Order is free: "rose 12% to 34%" may become "went from 12% to 34%". Spelling a number out ("three" for "3") is
rejected on purpose, because the guard cannot tell it is the same number.
"""

from __future__ import annotations

import re
from collections import Counter

_PATTERNS = [
    ("cite", re.compile(r"\\(?:cite[a-zA-Z]*|ref|eqref|autoref|cref|Cref|pageref|label|url|href|footnote)\*?"
                        r"(?:\[[^\]\n]*\])*\{[^}\n]*\}")),
    ("math", re.compile(r"\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]")),
    ("url", re.compile(r"https?://[^\s)\]}>]+")),
    ("quote", re.compile(r'"[^"\n]{1,400}"|\u201c[^\u201d\n]{1,400}\u201d|``[^\'\n]{1,400}\'\'')),
    ("bracket", re.compile(r"\[\d+(?:\s*[,\u2013-]\s*\d+)*\]")),
    ("authoryear", re.compile(r"\((?:[^()]{0,160}?\b(?:1[89]|20)\d{2}[a-z]?\b[^()]{0,80}?)\)")),
]
# A label that mixes letters and digits is one token: H1, H2a, F1, GPT-4, COVID-19, Llama-3.1, 5G, 1990s, 2nd.
_LABEL = re.compile(r"(?<![\w.])(?:[A-Za-z]+-?\d[\w.-]*|\d+[A-Za-z][A-Za-z\d]*(?![-+]\d))(?<![.-])")
# A number keeps its sign, grouping, decimals, exponent and an attached unit or %: -0.5, 4,210, .05, 1e-5, 10ms, 1.5x.
_NUMBER = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?(?<=\d)(?:[eE][-+]?\d+)?[A-Za-z%]*")
_ACRONYM = re.compile(r"\b[A-Z][A-Za-z0-9]*[A-Z][A-Za-z0-9-]*\b")

# Words that carry a claim's direction or truth. Their counts must match, so "increased" cannot become "decreased"
# and a "not" cannot appear or vanish. "not just / not only / not merely / not simply" is the tell the rewrite is
# meant to remove, so that "not" is not counted.
_NEG = re.compile(r"\b(?:not|no|never|nor|neither|none|without|cannot)\b|n't\b", re.I)
_NOT_JUST = re.compile(r"\bnot\s+(?:just|only|merely|simply)\b", re.I)
# Throat-clearing frames are what the rewrite removes, so their modal verb or "above" is not counted:
# "It should be noted that X" may become "X", and "As mentioned above, X" may become "X".
_FRAMES = re.compile(r"\bit\s+(?:should|must|can|could|may|might|would)\s+be\s+(?:noted|emphasi[sz]ed|stressed|"
                     r"mentioned|seen|argued|observed|said|pointed\s+out|highlighted)\b|"
                     r"\bas\s+(?:was\s+)?(?:mentioned|noted|discussed|shown|stated|described)\s+above\b|"
                     r"\b(?:one|we)\s+(?:can|could|may|might|should|must)\s+(?:note|say|argue|observe)\s+that\b", re.I)
_UP = re.compile(r"\b(?:increas\w*|rose|rise[sn]?|rising|higher|highest|greater|greatest|more|most|larger|largest|"
                 r"gain\w*|improv\w*|outperform\w*|exceed\w*|positive\w*|above|over)\b", re.I)
# A hedge's strength lives in its modal verb: "can serve as" may become "can be", never "is".
_MODAL = re.compile(r"\b(?:can|could|may|might|must|should|would|will|shall)\b|\bcan't\b|\bwon't\b", re.I)
# Hedge words other than modals. "the potential of" (a noun) is not a hedge; "potentially" is.
_HEDGE = re.compile(r"\b(?:potentially|possibl[ey]|perhaps|(?:un)?likely|probabl[ey]|presumabl[ey]|arguabl[ey]|"
                    r"suggest(?:s|ed|ing)?|appear(?:s|ed|ing)?|seem(?:s|ed|ing)?|somewhat|partly|partially|"
                    r"approximately|roughly|tentative(?:ly)?)\b", re.I)
# Scope words: a list after them is open-ended, and dropping one makes the list read as complete.
_SCOPE = re.compile(r"\b(?:including|includes|such\s+as|for\s+example|for\s+instance|among\s+others|e\.g\.|"
                    r"etc\.)", re.I)
_STACKED = re.compile(r"\b(can|could|may|might|would)\s+(?:potentially|possibly|perhaps|conceivably)\b", re.I)
_DOWN = re.compile(r"\b(?:decreas\w*|declin\w*|fell|fall\w*|lower|lowest|less|least|fewer|fewest|smaller|smallest|"
                   r"reduc\w*|drop\w*|worse\w*|underperform\w*|negative\w*|below|under)\b", re.I)


def protected(text: str) -> Counter:
    """The multiset of protected tokens in a piece of text."""
    found: Counter = Counter()
    rest = text.replace("\u2212", "-")
    for kind, rx in _PATTERNS:
        for m in rx.finditer(rest):
            found[(kind, re.sub(r"\s+", " ", m.group(0)))] += 1
        rest = rx.sub(lambda m: " " * len(m.group(0)), rest)
    for kind, rx in (("label", _LABEL), ("number", _NUMBER)):
        for m in rx.finditer(rest):
            if any(c.isdigit() for c in m.group(0)):
                found[(kind, m.group(0))] += 1
        rest = rx.sub(lambda m: " " * len(m.group(0)), rest)
    for m in _ACRONYM.finditer(rest):
        found[("term", m.group(0))] += 1
    if "\ufffc" in rest:  # an equation, footnote mark or picture in a Word paragraph
        found[("object", "an equation, note or picture")] = rest.count("\ufffc")
    words = _STACKED.sub(r"\1", _FRAMES.sub(" ", _NOT_JUST.sub("just", rest)))
    for kind, rx in (("negation", _NEG), ("up", _UP), ("down", _DOWN), ("modal", _MODAL), ("hedge", _HEDGE),
                     ("scope", _SCOPE)):
        n = len(rx.findall(words))
        if n:
            found[(kind, "#" + kind)] = n
    return found


_CITES = [rx for kind, rx in _PATTERNS if kind in ("cite", "bracket", "authoryear")]
_BREAK = re.compile(r"[.!?][)\]'\"\u201d]*\s+[A-Z(\\]")
_TAIL = re.compile(r"[\s.,;:!?)\]}'\"\u201d]*$")


def closing_citations(text: str) -> list[str]:
    """Citations followed by nothing but closing punctuation: they cover the whole span before them."""
    out = []
    for rx in _CITES:
        for m in rx.finditer(text):
            if _TAIL.fullmatch(text[m.end():]):
                out.append(re.sub(r"\s+", " ", m.group(0)))
    return out


def check(original: str, revised: str) -> tuple[bool, str]:
    """(ok, reason). ok is False when the rewrite changes any protected token."""
    if not revised or not revised.strip():
        return False, "empty rewrite"
    a, b = protected(original), protected(revised)
    if a == b:
        closing = closing_citations(original)
        moved = [c for c in closing if c not in closing_citations(revised)]
        if moved:
            return False, "moves " + ", ".join(moved) + " away from the end, so a claim loses its source"
        if closing and len(_BREAK.findall(revised)) > len(_BREAK.findall(original)):
            return False, "splits a sentence that ends with " + closing[0] + ", so one part loses its source"
        return True, ""
    lost = a - b
    added = b - a
    parts = []
    if lost:
        parts.append("drops " + ", ".join(t for _, t in sorted(lost)))
    if added:
        parts.append("adds " + ", ".join(t for _, t in sorted(added)))
    return False, "; ".join(parts)
