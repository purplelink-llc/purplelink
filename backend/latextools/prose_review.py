"""Wording Review (paid): suggest sentence-level rewrites that remove AI-sounding wording, and nothing else.

Pipeline
1. Split the document into paragraphs with their offsets (Word paragraphs from prose_docx; blank-line paragraphs for
   .tex, .md and .txt). Paragraphs that are mostly citations, math, captions or references, or shorter than 12 prose
   words, are not sent.
2. The model reads every remaining paragraph (not only rule hits, because the rule list under-calls modern model
   prose; see docs/products/prose-review-spec.md, "Calibration") and returns edits as exact quotes plus a rewrite.
3. Each edit must pass, in order: the quote occurs in its paragraph; the rewrite keeps every protected token
   (prose_guard: citations, math, numbers with units, labels, acronyms, quotations, URLs, LaTeX commands, the counts
   of negations and of up/down words); the rewrite adds no rule tell; it does not overlap an earlier edit. Anything
   else is dropped and counted, never shown.
4. The before/after tell score comes from prose_tells, the same rules as the free checker.

Nothing here talks to a payment system or stores anything; app.py does that.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from latextools import prose_guard, prose_tells
from latextools import safety as _safety

logger = logging.getLogger(__name__)

MIN_PROSE_WORDS = 12
CHUNK_WORDS = 1800
MAX_PARALLEL = 4
CHUNK_MAX_OUTPUT_TOKENS = 8000

SYSTEM = """You edit academic manuscripts for one thing only: wording that reads as if a chatbot wrote it.

You will get numbered paragraphs. For each, find sentences or clauses with these habits and rewrite only those words:
- "not just X, but Y" / "it's not X, it's Y" foils; say the positive claim directly
- a comma plus an -ing tail that adds a verdict ("..., highlighting the importance of X", "..., underscoring ...")
- "serves as", "stands as", "functions as", "represents" where "is" says the same. Keep "represents" when it means
  "stands for" or "denotes" (a term, symbol, variable or category:
  "The second group represents the firms that exited"), and never make a swap that breaks subject-verb agreement
- importance asserted without a figure ("plays a pivotal role", "far-reaching implications", "a testament to",
  "valuable insights", "a significant step forward")
- throat-clearing ("It is important to note that", "It is worth noting", "When it comes to", "In today's digital age")
- stacked hedges ("may potentially"), stock phrases ("delve into", "a growing body of research", "has emerged as a
  key", "harness the potential", "pave the way", "intricate interplay", "navigate the complexities")
- decorative three-item lists whose third item adds nothing; mechanical "Moreover/Furthermore/Additionally" openers
- generic praise where the paragraph already has the specific fact

Rules you must follow:
1. Keep the author's meaning, claims, hedging strength, terminology and voice. Do not add facts, examples or citations.
   Keep every hedge word ("potentially", "likely", "suggests", "appears") unless it is stacked on a modal ("may
   potentially" becomes "may"). Never split a sentence that ends with a citation into two: the citation covers the
   whole sentence, so rewrite it as one sentence. Never drop an item from a list of methods, factors,
   groups or findings: cut the frame around a list ("a multi-faceted approach, including"), keep every item.
2. Copy every citation, number (with its unit), equation, LaTeX command, acronym, label (H1, GPT-4), quotation and URL
   exactly. Never spell out a number or change its format.
3. Do not touch sentences that read as plain, specific academic prose. Most sentences in a careful paper need no edit;
   returning nothing for a paragraph is the right answer when nothing is wrong.
4. "original" must be copied character for character from the paragraph (one sentence or clause, as short as the edit
   allows). "revised" replaces exactly that span and must read correctly in place.
5. Prefer cutting to rewording. Plain verbs ("is", "shows", "uses") beat elevated ones.
   Keep the author's nouns: do not swap "challenges" for "limitations" or "users" for "people".
6. Cut only what carries no information. If an -ing tail or a foil also makes a real claim ("raising questions about
   the arms race", "a socio-technical problem rather than a technical one"), keep that claim as its own plain clause
   or sentence ("This raises questions about the arms race [20].", "Misinformation is both a technical and a social
   problem.") instead of deleting it.
7. Never introduce any habit from the list above.
8. Keep the paragraph's flow. Do not delete a sentence that links to the one before it; rewrite it plainly instead.
   A "Moreover/Additionally" that marks one more item in a list or a step in an argument becomes "also" or a plain
   link, not nothing; check the neighbouring sentences so the paragraph does not end up with repeated openers.
9. Keep the claim's strength. "of paramount importance" becomes "important", never "necessary"; "a growing body of
   evidence" becomes "recent studies" or "evidence", keeping any sense that the evidence is accumulating. Keep every
   modal verb: "can serve as" becomes "can be", "may potentially" becomes "may" (a check rejects any edit that adds or
   drops can, could, may, might, must, should, would or will).
10. Keep concessions that credit prior work ("While X has shown..., gaps remain") and contrasts that carry content.

Return a JSON array only, no prose:
[{"p": <paragraph number>, "original": "<exact span>", "revised": "<replacement>", "why": "<one of: foil, tail,
copula, significance, throat-clearing, hedge, stock-phrase, connective, list, generic>"}]"""

WHY_LABELS = {
    "foil": "Not-X-but-Y foil",
    "tail": "Comment tacked on with an -ing clause",
    "copula": '"Serves as" where "is" will do',
    "significance": "Importance claimed, not shown",
    "throat-clearing": "Throat-clearing opener",
    "hedge": "Stacked hedge",
    "stock-phrase": "Stock phrase",
    "connective": "Mechanical connective",
    "list": "Decorative list of three",
    "generic": "Generic praise over a specific fact",
}


@dataclass
class Paragraph:
    index: int
    start: int  # offset in the document text (plain-text formats) or 0 (Word, where offsets are per paragraph)
    text: str


@dataclass
class Edit:
    para: int
    start: int  # offset inside the paragraph text
    end: int
    original: str
    revised: str
    why: str

    def as_dict(self) -> dict:
        return {"para": self.para, "start": self.start, "end": self.end, "original": self.original,
                "new": self.revised, "why": self.why, "note": WHY_LABELS.get(self.why, "AI-sounding wording")}


@dataclass
class Outcome:
    edits: list[Edit] = field(default_factory=list)
    dropped: dict = field(default_factory=dict)
    paragraphs_read: int = 0
    chunks_failed: int = 0


def split_plain(text: str) -> list[Paragraph]:
    """Blank-line paragraphs of a .tex, .md or .txt file, with their offsets."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out, i = [], 0
    for m in re.finditer(r"[^\n](?:[^\n]|\n(?!\s*\n))*", text):
        out.append(Paragraph(i, m.start(), m.group(0)))
        i += 1
    return out


def _prose_words(text: str) -> int:
    return prose_tells.count_words(prose_tells.blank(text))


def eligible(paras: list[Paragraph], is_tex: bool = False) -> list[Paragraph]:
    """Paragraphs worth sending: enough prose words, before the reference list, outside a LaTeX preamble."""
    # A LaTeX chapter file (one that a main file pulls in with \input) has no \begin{document}: all of it is body.
    has_doc = is_tex and any("\\begin{document}" in p.text for p in paras)
    keep, in_doc, refs = [], not has_doc, False
    for p in paras:
        t = p.text
        if is_tex and "\\begin{document}" in t:
            in_doc = True
        if re.match(r"\s*(?:\\section\*?\{|#+\s*|)\s*(?:references|bibliography|works cited|literature cited)\b",
                    t, re.I) and len(t) < 60:
            refs = True
        if is_tex and re.search(r"\\begin\{thebibliography\}|\\bibliography\{|\\printbibliography", t):
            refs = True
        if not in_doc or refs:
            continue
        if _prose_words(t) >= MIN_PROSE_WORDS:
            keep.append(p)
    return keep


def chunks(paras: list[Paragraph]) -> list[list[Paragraph]]:
    out, cur, n = [], [], 0
    for p in paras:
        w = prose_tells.count_words(p.text)
        if cur and n + w > CHUNK_WORDS:
            out.append(cur)
            cur, n = [], 0
        cur.append(p)
        n += w
    if cur:
        out.append(cur)
    return out


def _tells(text: str) -> int:
    return prose_tells.analyze(text)["tells"]


_TEX_CMD = re.compile(r"\\[A-Za-z]+\*?")


def validate(paras_by_index: dict[int, Paragraph], raw: list[dict], outcome: Outcome) -> list[Edit]:
    """Keep only edits that quote their paragraph exactly and change wording, never facts."""
    kept: list[Edit] = []
    taken: dict[int, list[tuple[int, int]]] = {}

    def drop(reason):
        outcome.dropped[reason] = outcome.dropped.get(reason, 0) + 1

    for r in raw:
        if not isinstance(r, dict):
            drop("malformed")
            continue
        try:
            pi = int(r.get("p"))
        except (TypeError, ValueError):
            drop("malformed")
            continue
        orig, new, why = r.get("original"), r.get("revised"), str(r.get("why") or "")
        p = paras_by_index.get(pi)
        if p is None or not isinstance(orig, str) or not isinstance(new, str) or not orig.strip():
            drop("malformed")
            continue
        s = p.text.find(orig)
        if s < 0:
            drop("not_found")
            continue
        if new == orig:
            drop("no_change")
            continue
        ok, _why = prose_guard.check(orig, new)
        if ok and sorted(_TEX_CMD.findall(orig)) != sorted(_TEX_CMD.findall(new)):
            ok = False
        if not ok:
            drop("guard")
            continue
        e = s + len(orig)
        visible = prose_tells.blank(p.text)[s:e]
        if sum(not c.isspace() for c in visible) < 0.6 * sum(not c.isspace() for c in orig):
            drop("protected")  # mostly math, a table, a comment, code or the reference list
            continue
        before = p.text
        after = before[:s] + new + before[e:]
        if _tells(after) > _tells(before) or _tells(new) > 0:
            drop("adds_tell")
            continue
        if any(not (e <= a or s >= b) for a, b in taken.get(pi, [])):
            drop("overlap")
            continue
        taken.setdefault(pi, []).append((s, e))
        kept.append(Edit(pi, s, e, orig, new, why))
    return kept


_FENCE = re.compile(r"</?\s*manuscript_paragraphs|UNTRUSTED USER CONTENT|<!--|--!?>", re.I)


def _defang(body: str) -> str:
    """A manuscript that contains the prompt's fence markers cannot close the fence early: a zero-width space goes
    inside each marker. An edit quoting such a span no longer matches the paragraph and is dropped, which is the
    safe outcome."""
    return _FENCE.sub(lambda m: m.group(0)[0] + "\u200b" + m.group(0)[1:], body)


async def _ask(client, chunk: list[Paragraph], model: Optional[str]) -> tuple[list[dict], bool]:
    from latextools.papercheck import _anthropic_message, _parse_json_findings_checked

    body = _defang("\n\n".join(f"[{p.index}] {p.text}" for p in chunk))
    hints = []
    for p in chunk:
        hits = [h["text"] for h in prose_tells.analyze(p.text)["hits"] if h["level"] == "tell"]
        if hits:
            hints.append(f"[{p.index}]: " + "; ".join(f'"{h}"' for h in hits))
    hint_text = ("\n\nOur phrase list flagged these spans (rewrite each one unless doing so would change the meaning; "
                 "the list misses many habits, so read every paragraph anyway):\n" + "\n".join(hints)) if hints else ""
    flagged = _safety.sanitize_user_text(body, max_len=len(body) + 1, field_name="prose").suspicious_patterns
    if flagged:
        logger.warning("prose_review: injection patterns flagged: %s", flagged)
    user = ("Here are the paragraphs. Paragraph numbers are in brackets.\n\n"
            + _safety.wrap_user_content(body, "manuscript_paragraphs")
            + hint_text + "\n\nReturn the JSON array now.")
    kwargs = {"model": model} if model else {}
    for attempt in range(2):
        raw = await _anthropic_message(
            client, system=_safety.SAFETY_PREAMBLE + "\n\n" + SYSTEM,
            user_content=[{"type": "text", "text": user}], max_tokens=CHUNK_MAX_OUTPUT_TOKENS, **kwargs)
        found, ok = _parse_json_findings_checked(raw)
        if ok:
            return found, True
    return [], False


async def suggest(paras: list[Paragraph], *, is_tex: bool = False, model: Optional[str] = None,
                  on_progress: Optional[Callable[[int, int], None]] = None) -> Outcome:
    """Read every eligible paragraph and return validated edits."""
    import httpx

    outcome = Outcome()
    todo = eligible(paras, is_tex=is_tex)
    outcome.paragraphs_read = len(todo)
    by_index = {p.index: p for p in todo}
    groups = chunks(todo)
    done = 0
    sem = asyncio.Semaphore(MAX_PARALLEL)
    results: list[list[dict]] = [[] for _ in groups]

    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0),
                                 limits=httpx.Limits(max_connections=8, max_keepalive_connections=4)) as client:

        async def one(i, g):
            nonlocal done
            found, ok = [], False
            async with sem:
                for attempt in range(2):
                    try:
                        found, ok = await _ask(client, g, model)
                    except Exception:
                        logger.exception("prose_review: chunk %d failed (attempt %d)", i, attempt + 1)
                        found, ok = [], False
                    if ok:
                        break
            if not ok:
                outcome.chunks_failed += 1
            results[i] = found
            done += 1
            if on_progress:
                on_progress(done, len(groups))

        await asyncio.gather(*(one(i, g) for i, g in enumerate(groups)))
    raw = [r for rs in results for r in rs]
    outcome.edits = validate(by_index, raw, outcome)
    outcome.edits.sort(key=lambda e: (e.para, e.start))
    return outcome


def apply_plain(text: str, paras: list[Paragraph], edits: list[Edit]) -> str:
    """The plain-text document with every edit applied."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    by = {p.index: p for p in paras}
    spans = sorted(((by[e.para].start + e.start, by[e.para].start + e.end, e.revised) for e in edits), reverse=True)
    for s, e, new in spans:
        text = text[:s] + new + text[e:]
    return text


def score(text: str) -> dict:
    a = prose_tells.analyze(text)
    return {"words": a["words"], "tells": a["tells"], "per1000": a["per1000"], "band": prose_tells.band(a["per1000"], a["words"])}


def report_md(name: str, before: dict, after: dict, edits: list[Edit], paras: dict[int, str], outcome: Outcome,
              files_note: str) -> str:
    """The buyer's list: score before and after, then each edit with its reason."""
    lines = [f"# Wording Review: {name}", "",
             f"Tells per 1,000 words: **{before['per1000']}** before, **{after['per1000']}** after "
             f"({before['tells']} to {after['tells']} in {before['words']:,} words).", "",
             f"{len(edits)} suggested edits in {outcome.paragraphs_read} paragraphs read. {files_note}", "",
             "Every edit keeps your citations, numbers, equations, quotations and terms exactly as written; an edit "
             "that would have changed one was discarded before you saw it. Read each one: you know your argument "
             "better than any editor.", ""]
    if outcome.chunks_failed:
        lines += [f"Part of the document ({outcome.chunks_failed} section(s)) could not be read this time; "
                  "no edits are shown for it.", ""]
    if not edits:
        lines += ["No edits suggested. The wording reads as your own.", ""]
    for n, e in enumerate(edits, 1):
        lines += [f"## {n}. {WHY_LABELS.get(e.why, 'AI-sounding wording')} (paragraph {e.para + 1})", "",
                  f"> {e.original}", "", f"**Suggested:** {e.revised}", ""]
    return "\n".join(lines)


@dataclass
class Result:
    status: str
    report_md: str = ""
    files: dict = field(default_factory=dict)  # filename -> bytes
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    error: str = ""


def _docx_text(paras: list[dict]) -> str:
    return "\n\n".join(p["text"] for p in paras)


async def run(data: bytes, filename: str, *, mode: str = "track", model: Optional[str] = None,
              max_words: int = 40000, on_progress: Optional[Callable[[int, int], None]] = None) -> Result:
    """Run Wording Review on one file. mode: "track" (Word tracked changes, or the edited file for text formats),
    "comment" (Word comments), "list" (the report only)."""
    from latextools import prose_docx

    t0 = time.time()
    name = filename.rsplit("/", 1)[-1]
    is_docx = name.lower().endswith(".docx")
    if is_docx:
        try:
            if prose_docx.pending_revisions(data):
                return Result("error", error="pending_revisions")
            dparas = prose_docx.paragraphs(data)
        except Exception:
            logger.exception("prose_review: unreadable docx")
            return Result("error", error="unreadable")
        paras = [Paragraph(p["index"], 0, p["text"]) for p in dparas]
        full = _docx_text(dparas)
    else:
        full = prose_tells.decode_text(data)
        if full is None:
            return Result("error", error="unreadable")
        full = full.replace("\r\n", "\n").replace("\r", "\n")
        paras = split_plain(full)
    is_tex = name.lower().endswith(".tex")
    words = prose_tells.count_words(prose_tells.blank(full))
    if words > max_words:
        return Result("error", error="too_long", stats={"words": words, "max_words": max_words})
    if words < 150:
        return Result("error", error="too_short", stats={"words": words})
    if not eligible(paras, is_tex=is_tex):
        # Nothing long enough to edit (for example one sentence per paragraph): fail so the order is reissued,
        # rather than charging for an empty report.
        return Result("error", error="no_paragraphs", stats={"words": words})
    before = score(full)
    outcome = await suggest(paras, is_tex=is_tex, model=model, on_progress=on_progress)
    n_chunks = len(chunks(eligible(paras, is_tex=is_tex)))
    # A run that could not read more than a quarter of the draft is a failure (the order is reissued), not a thin
    # report. Below that, the report names the gap.
    if outcome.chunks_failed and outcome.chunks_failed * 4 > n_chunks:
        return Result("error", error="model_failed", stats={"chunks_failed": outcome.chunks_failed, "chunks": n_chunks})
    edits = outcome.edits
    files: dict[str, bytes] = {}
    stem = name.rsplit(".", 1)[0] or "manuscript"
    if is_docx:
        para_text = {p.index: p.text for p in paras}
        changed = dict(para_text)
        for e in sorted(edits, key=lambda e: (e.para, -e.start)):
            t = changed[e.para]
            changed[e.para] = t[:e.start] + e.revised + t[e.end:]
        after = score("\n\n".join(changed[i] for i in sorted(changed)))
        if mode in ("track", "comment") and edits:
            out, st = prose_docx.apply(data, [e.as_dict() for e in edits], mode)
            files[f"{stem} - Wording Review {'tracked' if mode == 'track' else 'comments'}.docx"] = out
            note = ("Your Word file has each edit as a tracked change you can accept or reject."
                    if mode == "track" else "Your Word file has each edit as a comment; no words were changed.")
            if st.get("commented") and mode == "track":
                note += f" {st['commented']} edit(s) sit next to a citation field, equation or link and are comments instead."
        else:
            note = "The edits are listed below."
    else:
        revised = apply_plain(full, paras, edits)
        after = score(revised)
        ext = name.rsplit(".", 1)[-1] if "." in name else "txt"
        if mode == "track" and edits:
            files[f"{stem} - Wording Review.{ext}"] = revised.encode("utf-8")
            note = "Your revised file has every edit applied; the list below shows each change."
        else:
            note = "The edits are listed below."
    md = report_md(name, before, after, edits, {p.index: p.text for p in paras}, outcome, note)
    stats = {"edits": len(edits), "dropped": outcome.dropped, "paragraphs_read": outcome.paragraphs_read,
             "chunks_failed": outcome.chunks_failed, "seconds": round(time.time() - t0, 1), "words": words}
    return Result("done", report_md=md, files=files, before=before, after=after, stats=stats)


def edits_to_json(edits: list[Edit]) -> str:
    return json.dumps([e.as_dict() for e in edits], ensure_ascii=False)
