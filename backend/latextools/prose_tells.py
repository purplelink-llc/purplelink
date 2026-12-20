"""Wording Review tell counter: a line-for-line port of site/tools/wording-review/prose-core.js.

The browser checker and the paid Wording Review must give the same score for the same text, so both read one rule file
(prose_rules.json here, a byte-identical copy of site/tools/wording-review/prose-rules.json; a test checks) and both
follow the same steps:

1. Ignore everything after the reference list; blank citations, math, LaTeX commands, URLs and quoted text by
   replacing each character with a space, so positions in the blanked text are positions in the original.
2. Run each rule's patterns over the blanked text. A hit overlapping an earlier hit is dropped, tells before notes.
3. Score = tells per 1,000 words, rounded half up to one decimal. Notes are listed, not counted.

Regexes run with re.I | re.A so that \\b, \\w and \\s mean what they mean in JavaScript without the u flag. Positions
are code points here and UTF-16 units in JavaScript; they differ only for characters outside the BMP (emoji), so the
parity test compares counts and hit text, not positions.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

RULES_PATH = Path(__file__).with_name("prose_rules.json")
_FLAGS = re.I | re.A

_USPACE = re.compile("[\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]", re.A)
_REFS = re.compile(
    r"(^[ \t]*(?:\\section\*?\{[ \t]*)?(?:references|bibliography|works cited|literature cited|reference list)"
    r"[ \t]*\}?[ \t:]*$)|\\bibliography\{|\\begin\{thebibliography\}|\\printbibliography",
    re.I | re.M | re.A,
)
_COMMENT = re.compile(r"(^|[^\\])(%.*)$", re.M | re.A)
_TEX = re.compile(r"\\(?:documentclass|usepackage|begin\{|section|subsection|paragraph\{|cite[a-zA-Z]*\{|emph\{|textbf\{|label\{|ref\{|item\b)", re.A)
_BLANK = [
    re.compile(r"\\[$&#_%]", re.A),
    re.compile(r"\\begin\{(equation|align|gather|multline|eqnarray|displaymath|math|verbatim|lstlisting|minted|tabular|"
               r"tabularx|longtable)\*?\}[\s\S]*?\\end\{\1\*?\}", re.A),
    re.compile(r"\$\$[\s\S]*?\$\$", re.A),
    re.compile(r"\\\[[\s\S]*?\\\]", re.A),
    re.compile(r"\\\([\s\S]*?\\\)", re.A),
    re.compile(r"\$[^$\n]*\$", re.A),
    re.compile(r"\\(?:cite[a-zA-Z]*|ref|eqref|autoref|cref|Cref|label|url|href|includegraphics|input|include|"
               r"bibliographystyle|usepackage|documentclass)\*?(?:\[[^\]\n]*\])*\{[^}\n]*\}", re.A),
    re.compile(r"https?://[^\s)\]}>]+", re.A),
    re.compile(r"\[\d+(?:\s*[,\u2013-]\s*\d+)*\]", re.A),
    re.compile(r"``[^'\n]{1,400}''", re.A),
    re.compile(r'"[^"\n]{1,400}"', re.A),
    re.compile("\u201c[^\u201d\n]{1,400}\u201d", re.A),
    re.compile(r"\\[a-zA-Z]+\*?", re.A),
    re.compile(r"[{}~]", re.A),
]
_LEAD = re.compile(r"[.!?\s]", re.A)
_ALNUM = re.compile(r"[A-Za-z0-9]", re.A)


def _spaces(s: str) -> str:
    return re.sub(r"[^\n]", " ", s, flags=re.A)


def normalize(text) -> str:
    t = "" if text is None else str(text)
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    return _USPACE.sub(" ", t)


def blank(text) -> str:
    t = normalize(text)
    m = _REFS.search(t)
    if m:
        t = t[: m.start()] + _spaces(t[m.start():])
    # % starts a comment only in LaTeX. In plain text or Word, "94% of the labels" is a percentage.
    if _TEX.search(t):
        t = _COMMENT.sub(lambda m: m.group(1) + _spaces(m.group(2)), t)
    for rx in _BLANK:
        t = rx.sub(lambda m: _spaces(m.group(0)), t)
    return t.replace("\u2019", "'")


def count_words(blanked: str) -> int:
    return sum(1 for part in re.split(r"\s+", blanked, flags=re.A) if _ALNUM.search(part))


def decode_text(data: bytes) -> str | None:
    """Text of an uploaded .tex/.txt/.md file, or None when it is not text. UTF-8 (with or without a BOM) first,
    UTF-16 only with its BOM, then Windows-1252, which is what Notepad and older Word "Plain Text" saves use. The
    old order tried UTF-16 next, which turns any non-UTF-8 byte string of even length into nonsense characters, so a
    Windows-1252 draft with one accented letter was refused as "under 150 words of prose"."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        text = data.decode("cp1252")
    except UnicodeDecodeError:
        return None
    # Binary files decode as cp1252 too; real text has almost no control characters besides tab and newlines.
    ctrl = sum(1 for c in text if ord(c) < 32 and c not in "\t\n\r\f")
    return None if ctrl > max(2, len(text) // 200) else text


def round1(x: float) -> float:
    return math.floor(x * 10 + 0.5) / 10


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_rules(path: Path | str = RULES_PATH) -> dict:
    return _load(str(path))


def _compile(rules: list[dict]) -> list[tuple[dict, int, list[re.Pattern]]]:
    return [(r, i, [re.compile(p, _FLAGS) for p in r["patterns"]]) for i, r in enumerate(rules)]


def _collect(compiled, blanked: str, level: str) -> list[dict]:
    hits = []
    for rule, index, pats in compiled:
        if rule["level"] != level:
            continue
        for rx in pats:
            for m in rx.finditer(blanked):
                start, end = m.start(), m.end()
                if start == end:
                    continue
                while start < end and _LEAD.match(blanked, start):
                    start += 1
                hits.append({"id": rule["id"], "level": level, "ruleIndex": index, "start": start, "end": end})
    hits.sort(key=lambda h: (h["start"], -(h["end"] - h["start"]), h["ruleIndex"]))
    return hits


def _overlaps(a: dict, kept: list[dict]) -> bool:
    return any(a["start"] < k["end"] and k["start"] < a["end"] for k in kept)


def analyze(text, ruleset: dict | None = None) -> dict:
    ruleset = ruleset or load_rules()
    src = normalize(text)
    blanked = blank(src)
    compiled = _compile(ruleset["rules"])
    kept: list[dict] = []
    for level in ("tell", "note"):
        for h in _collect(compiled, blanked, level):
            if not _overlaps(h, kept):
                kept.append(h)
    kept.sort(key=lambda h: h["start"])
    words = count_words(blanked)
    tells = notes = 0
    by_rule: dict[str, int] = {}
    for h in kept:
        h["text"] = src[h["start"]: h["end"]]
        if h["level"] == "tell":
            tells += 1
        else:
            notes += 1
        by_rule[h["id"]] = by_rule.get(h["id"], 0) + 1
        del h["ruleIndex"]
    return {
        "words": words, "tells": tells, "notes": notes, "byRule": by_rule, "hits": kept,
        "per1000": round1(tells * 1000 / words) if words else 0,
    }


def band(per1000: float, words: int) -> str:
    if words < 150:
        return "short"
    if per1000 < 1:
        return "low"
    if per1000 < 3:
        return "some"
    return "high"
