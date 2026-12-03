"""Deep citation audit for Paper Review (Layer 2 deepening).

Pure logic + injected-IO helpers so the bulk of the module is unit-testable
without network or Anthropic access. The async fetch/assess wrappers and the
run_citation_audit orchestrator are the only parts that touch I/O.

Flow:
  1. extract_claim_citations  — sentence <-> citation pairs from the body.
  2. rank_claims              — order by how load-bearing the claim is.
  3. fetch_source_abstract    — OpenAlex -> Semantic Scholar -> CrossRef.
  4. assess_claims            — batched LLM verdict per claim/abstract pair.
  5. run_citation_audit       — wire it together, return an audit dict.
"""
from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Optional

from latextools import safety as _safety
from .papercheck import _anthropic_message, _parse_json_findings, crossref_get, paced_get

logger = logging.getLogger(__name__)

MAX_AUDIT_PAIRS = 40
ASSESS_BATCH_SIZE = 8
# Eight verdicts with a quote and a rationale each run 1,100 to 1,500+ output tokens on the 5.x models; a
# 1,500 cap truncated most batches on 2026-10-09 (the JSON then failed to parse and every item in the batch
# became "Source unavailable"), so the cap is 4,000.
#
# Cascade (benchmarked 2026-10-09 on 144 constructed pairs): Haiku 5.5 judges every citation at about $0.02 per
# 100 pairs (83% accuracy, 2.8% of supported claims wrongly flagged, every real problem flagged). Anything it
# does not call "Supported" is the only thing the report shows, so those items are re-judged by Opus 5.5
# ($0.73 per 100 pairs, 89%, no refusals) and the stronger verdict wins. Fable, the old default, cost $2.18 per
# 100 pairs and refused about a third of batches on biology content. Override with CITATION_AUDIT_MODEL and
# CITATION_AUDIT_VERIFY_MODEL; setting both to the same model turns the second pass off.
ASSESS_MAX_TOKENS = 4000
ASSESS_MODEL = os.environ.get("CITATION_AUDIT_MODEL", "claude-haiku-5-5")
VERIFY_MODEL = os.environ.get("CITATION_AUDIT_VERIFY_MODEL", "claude-opus-5-5")
VERDICTS = (
    "Supported",
    "Partially supported",
    "Not supported by abstract",
    "Contradicted",
    "Source unavailable",
)

# Sentence splitter: break after . ! ? when followed by a capital / paren / bracket.
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")
# Numeric citation markers: [12], [3, 4], [5-7], [5–7].
_NUM_CITE = re.compile(r"\[(\d{1,3}(?:\s*[,\-–]\s*\d{1,3})*)\]")
# An author token: optional lowercase nobiliary particles ("van der", "de")
# followed by a capitalized surname.
_AUTHOR = r"(?:[a-z]+\s+){0,2}[A-Z][A-Za-z\-]+"
# Author-year markers: (Smith et al., 2021), (van der Berg et al., 2021),
# (de Bruijn and Smith, 2018), (Smith, 2019a).
_AY_CITE = re.compile(
    r"\((" + _AUTHOR + r"(?:\s+et al\.?)?"
    r"(?:\s+(?:&|and)\s+" + _AUTHOR + r")?,?\s+\d{4}[a-z]?)\)"
)
# One author-year cite inside a group: "Smith et al., 2021", "Carlini and Wagner, 2017a", "Smith 2019".
_AY_ONE = r"(?:e\.g\.,?\s+|see\s+|cf\.\s+)?(" + _AUTHOR + r"(?:\s+et al\.?)?(?:\s+(?:&|and)\s+" + _AUTHOR + r")?,?\s+\d{4}[a-z]?)"
# Groups the single-cite pattern above misses (2026-12-02: a NeurIPS-style paper gave 0 claims, so the paid
# Citation Support Audit audited nothing): square brackets "[Carlini and Wagner, 2017a]" (natbib's default in the
# NeurIPS/ICML styles) and several cites in one group "(Bai et al., 2022b; Albert, 2023)".
_AY_GROUP = re.compile(r"[\(\[](" + _AY_ONE + r"(?:\s*;\s*" + _AY_ONE + r")*)[\)\]]")
_AY_ONE_RE = re.compile(_AY_ONE)
# The sentence split breaks after "et al." when "(2023)" follows, so "Zou et al. (2023) optimize ..." arrives as
# "Zou et al." and "(2023) optimize ...": the cite is read across that break and kept with the second part.
_NARRATIVE_TAIL = re.compile(r"(" + _AUTHOR + r"\s+et al)\.$")
_NARRATIVE_HEAD = re.compile(r"\((\d{4}[a-z]?)\)")
# Narrative cites (natbib \citet): "Zou et al. (2023)", "Carlini and Wagner (2017a)".
_AY_NARRATIVE = re.compile(r"(" + _AUTHOR + r"(?:\s+et al\.?)?(?:\s+(?:&|and)\s+" + _AUTHOR + r")?)\s+\((\d{4}[a-z]?)\)")


@dataclass
class ClaimCitation:
    """One sentence and the citation marker(s) attached to it."""
    claim_sentence: str
    ref_keys: list[str]
    location: str = ""
    salience: float = 0.0

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def _expand_numeric(inner: str) -> list[str]:
    """Expand '3, 4' -> ['3','4'] and '5-7' -> ['5','6','7']."""
    keys: list[str] = []
    for part in re.split(r"\s*,\s*", inner.strip()):
        m = re.match(r"(\d{1,3})\s*[\-–]\s*(\d{1,3})$", part)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo <= hi and hi - lo < 50:
                keys.extend(str(n) for n in range(lo, hi + 1))
        elif part.isdigit():
            keys.append(part)
    return keys


def _split_sentences(text: Optional[str]) -> list[str]:
    parts = _SENT_SPLIT.split(text or "")
    return [p.strip() for p in parts if p.strip()]


def extract_claim_citations(structure) -> list[ClaimCitation]:
    """Find every sentence in the body that carries a citation marker.

    Supports numeric ([12], [3,4], [5-7]) and author-year styles: (Smith, 2021),
    [Smith and Lee, 2021a], (Smith, 2021; Lee et al., 2020) and narrative Smith et al. (2021). Un-parseable markers are
    simply not matched (never raises).
    """
    claims: list[ClaimCitation] = []
    prev = ""
    for sent in _split_sentences(getattr(structure, "body", "") or ""):
        keys: list[str] = []
        tail, head = _NARRATIVE_TAIL.search(prev), _NARRATIVE_HEAD.match(sent)
        prev = sent
        for m in _NUM_CITE.finditer(sent):
            keys.extend(_expand_numeric(m.group(1)))
        for m in _AY_CITE.finditer(sent):
            keys.append(m.group(1).strip())
        for g in _AY_GROUP.finditer(sent):    # a lone "(Smith, 2021)" repeats a key above; the de-dup drops it
            for m in _AY_ONE_RE.finditer(g.group(1)):
                keys.append(m.group(1).strip())
        for m in _AY_NARRATIVE.finditer(sent):
            keys.append(f"{m.group(1).strip()}, {m.group(2)}")
        if tail and head:
            keys.append(f"{tail.group(1).strip()}., {head.group(1)}")
        if keys:
            # De-dup while preserving order.
            seen = set()
            uniq = [k for k in keys if not (k in seen or seen.add(k))]
            claims.append(ClaimCitation(claim_sentence=sent, ref_keys=uniq))
    return claims


_CAUSAL = re.compile(
    r"\b(show|shows|showed|demonstrate|demonstrates|demonstrated|prove|proves|"
    r"cause|causes|caused|improve|improves|improved|outperform|outperforms|"
    r"outperformed|increase|increases|increased|reduce|reduces|reduced|"
    r"significant|significantly|correlate|correlates|correlated|lead|leads)\b",
    re.IGNORECASE,
)
_SUPERLATIVE = re.compile(
    r"\b(first|best|state[- ]of[- ]the[- ]art|novel|unprecedented|only|"
    r"highest|lowest|largest|strongest)\b",
    re.IGNORECASE,
)
_HAS_NUMBER = re.compile(r"\d")


def _salience(sentence: str) -> float:
    """Higher = more load-bearing (the kind of claim a reviewer challenges)."""
    s = 0.0
    if _CAUSAL.search(sentence):
        s += 2.0
    if _HAS_NUMBER.search(sentence):
        s += 1.0
    if _SUPERLATIVE.search(sentence):
        s += 1.0
    return s


def rank_claims(claims: list[ClaimCitation]) -> list[ClaimCitation]:
    """Return claims ordered by salience (desc), stable for ties.

    Mutates each claim's `salience` field as a side effect so the report can
    show why a claim was prioritised.
    """
    for c in claims:
        c.salience = _salience(c.claim_sentence)
    return sorted(claims, key=lambda c: c.salience, reverse=True)


@dataclass
class SourceAbstract:
    """An abstract fetched (or not) for one cited reference."""
    ref_key: str
    text: Optional[str]
    status: str               # "ok" | "unavailable"
    source: str = ""          # "openalex" | "semantic_scholar" | "crossref"
    title: str = ""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def reconstruct_abstract(inverted_index: Optional[dict]) -> Optional[str]:
    """Rebuild plain text from an OpenAlex abstract_inverted_index."""
    if not inverted_index:
        return None
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted_index.items():
        for i in idxs:
            positions.append((i, word))
    if not positions:
        return None
    positions.sort(key=lambda p: p[0])
    return " ".join(word for _, word in positions)


_MAILTO = "ben@purplelink.llc"
_UA = "purplelink-paper-review/1.0 (mailto:ben@purplelink.llc)"

# Measured 2026-12-02 on a 40-claim audit: fetching every abstract at once drew 22-25 OpenAlex 429s ("this key can
# send 10 requests per second") and 9 CrossRef 429s, and 19-20 claims came back "Source unavailable" against 15
# when the same references were fetched one at a time. OpenAlex goes through its own pacer (8 per second, 3 in
# flight), Semantic Scholar through a gentler one, and CrossRef through crossref_get, which it shares with layer 2.
OPENALEX_MIN_INTERVAL = 0.125
OPENALEX_MAX_IN_FLIGHT = 3
S2_MIN_INTERVAL = 0.2
S2_MAX_IN_FLIGHT = 3


def _openalex_params(params: dict) -> dict:
    """Add the OpenAlex API key when the scholarly-apis Modal secret provides one.

    Keyless OpenAlex is capped at a $0.10 daily budget (about 1,000 requests) per IP; the key lifts that cap.
    Without the env var the request is exactly what it was before (local runs and tests stay keyless).
    """
    key = os.environ.get("OPENALEX_API_KEY", "").strip()
    return {**params, "api_key": key} if key else params


def _openalex_get(client, url: str, **kwargs):
    return paced_get(client, url, pool="openalex", interval=OPENALEX_MIN_INTERVAL,
                     max_in_flight=OPENALEX_MAX_IN_FLIGHT, **kwargs)


def _s2_get(client, url: str, **kwargs):
    return paced_get(client, url, pool="semantic-scholar", interval=S2_MIN_INTERVAL,
                     max_in_flight=S2_MAX_IN_FLIGHT, **kwargs)


async def _openalex(client, ref) -> Optional[SourceAbstract]:
    try:
        if getattr(ref, "doi", ""):
            resp = await _openalex_get(
                client, f"https://api.openalex.org/works/https://doi.org/{ref.doi}",
                params=_openalex_params({"mailto": _MAILTO}), timeout=10.0,
            )
        elif getattr(ref, "title", ""):
            resp = await _openalex_get(
                client, "https://api.openalex.org/works",
                params=_openalex_params({"search": ref.title[:200], "per-page": "1", "mailto": _MAILTO}),
                timeout=10.0,
            )
        else:
            return None
        if resp.status_code != 200:
            _log_lookup_status("openalex", resp.status_code)
            return None
        data = resp.json()
        work = data
        if "results" in data:
            results = data.get("results") or []
            if not results:
                return None
            work = results[0]
        text = reconstruct_abstract(work.get("abstract_inverted_index"))
        if not text:
            return None
        return SourceAbstract(
            ref_key="", text=text, status="ok", source="openalex",
            title=work.get("title") or "",
        )
    except Exception as e:
        logger.warning("citation audit: openalex abstract lookup failed: %s", type(e).__name__)
        return None


def _log_lookup_status(source: str, status: int) -> None:
    """A 429 or 5xx from an abstract source is an outage or a rate limit, not "no abstract": say so in the log.
    A 404 or other 4xx is an ordinary miss and stays quiet."""
    if status == 429 or status >= 500:
        logger.warning("citation audit: %s abstract lookup answered %s", source, status)


async def _semantic_scholar(client, ref) -> Optional[SourceAbstract]:
    try:
        if getattr(ref, "doi", ""):
            ident = f"DOI:{ref.doi}"
        elif getattr(ref, "arxiv_id", ""):
            ident = f"arXiv:{ref.arxiv_id}"
        else:
            return None
        resp = await _s2_get(
            client, f"https://api.semanticscholar.org/graph/v1/paper/{ident}",
            params={"fields": "title,abstract,tldr"}, timeout=10.0,
        )
        if resp.status_code != 200:
            _log_lookup_status("semantic_scholar", resp.status_code)
            return None
        data = resp.json()
        text = data.get("abstract")
        tldr = (data.get("tldr") or {}).get("text") if data.get("tldr") else None
        body = text or tldr
        if not body:
            return None
        return SourceAbstract(
            ref_key="", text=body, status="ok", source="semantic_scholar",
            title=data.get("title") or "",
        )
    except Exception as e:
        logger.warning("citation audit: semantic_scholar abstract lookup failed: %s", type(e).__name__)
        return None


async def _crossref_abstract(client, ref) -> Optional[SourceAbstract]:
    try:
        if not getattr(ref, "doi", ""):
            return None
        resp = await crossref_get(
            client, f"https://api.crossref.org/works/{ref.doi}",
            params={"mailto": _MAILTO}, headers={"User-Agent": _UA}, timeout=10.0,
        )
        if resp.status_code != 200:
            _log_lookup_status("crossref", resp.status_code)
            return None
        msg = (resp.json() or {}).get("message") or {}
        raw = msg.get("abstract")
        if not raw:
            return None
        text = re.sub(r"<[^>]+>", " ", raw)        # strip JATS-XML tags
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return None
        return SourceAbstract(
            ref_key="", text=text, status="ok", source="crossref",
            title=(msg.get("title") or [""])[0],
        )
    except Exception as e:
        logger.warning("citation audit: crossref abstract lookup failed: %s", type(e).__name__)
        return None


async def fetch_source_abstract(client, ref_key: str, ref) -> SourceAbstract:
    """Try OpenAlex -> Semantic Scholar -> CrossRef. Never raises.

    Returns a SourceAbstract with status 'unavailable' if no source yields an
    abstract — that is a first-class, honest outcome, never guessed.
    """
    for fetcher in (_openalex, _semantic_scholar, _crossref_abstract):
        got = await fetcher(client, ref)
        if got is not None:
            got.ref_key = ref_key
            return got
    return SourceAbstract(ref_key=ref_key, text=None, status="unavailable")


def _resolve_ref(ref_key: str, references: list) -> Optional["PaperReference"]:
    """Map a citation marker to a PaperReference.

    Numeric keys index 1-based into the reference list. Author-year keys match
    the first author surname + year against each reference's raw text.
    Returns None when no confident match exists.
    """
    key = ref_key.strip()
    if key.isdigit():
        i = int(key) - 1
        if 0 <= i < len(references):
            return references[i]
        return None
    # Author-year: pull surname + 4-digit year, look for both in raw. Skip
    # lowercase nobiliary particles ("van der", "de") so the captured surname
    # matches the keys extract_claim_citations produces (e.g. "van der Berg").
    surname = re.match(r"(?:[a-z]+\s+){0,2}([A-Z][A-Za-z\-]+)", key)
    year = re.search(r"\d{4}", key)
    if not surname or not year:
        return None
    sn, yr = surname.group(1).lower(), year.group(0)
    # "2017a" / "2017b": prefer the reference that carries the same suffix, so two same-year papers by one author
    # are not both read as the first.
    suffixed = re.search(r"\d{4}[a-z]\b", key)
    if suffixed:
        sy = suffixed.group(0).lower()
        for ref in references:
            raw = (getattr(ref, "raw", "") or "").lower()
            if sn in raw and re.search(r"(?<!\d)" + sy + r"(?![a-z])", raw):
                return ref
    for ref in references:
        raw = (getattr(ref, "raw", "") or "").lower()
        if sn in raw and yr in raw:
            return ref
    return None


@dataclass
class AuditFinding:
    claim_sentence: str
    ref_key: str
    verdict: str
    source_quote: Optional[str] = None
    rationale: str = ""
    location: str = ""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


_ASSESS_SYSTEM_CORE = (
    "You audit academic citations. For each numbered item you are given a "
    "CLAIM from a manuscript and the ABSTRACT of the source it cites. Decide "
    "whether the abstract supports the claim. Reply ONLY with a JSON array; "
    "one object per item with keys: index (int), verdict (one of "
    "\"Supported\", \"Partially supported\", \"Not supported by abstract\", "
    "\"Contradicted\"), source_quote (the abstract sentence that most bears "
    "on the claim, or null), rationale (one short sentence). Judge ONLY "
    "against the abstract text provided; if the abstract is silent, that is "
    "\"Not supported by abstract\", not a failure of the paper. Use hedged, "
    "non-accusatory language in the rationale."
)
_ASSESS_SYSTEM = _safety.SAFETY_PREAMBLE + "\n\n" + _ASSESS_SYSTEM_CORE


def _clamp_verdict(v: str) -> str:
    v = (v or "").strip()
    for canonical in VERDICTS:
        if v.lower() == canonical.lower():
            return canonical
    return "Not supported by abstract"


def _build_assess_prompt(batch: list) -> str:
    lines = []
    for i, (claim, src) in enumerate(batch):
        abstract_clean = _safety.sanitize_user_text(
            src.text or "", max_len=2000, field_name="source_abstract",
            keep_newlines=False,
        ).text
        claim_fence = _safety.wrap_user_content(claim.claim_sentence, "claim")
        abstract_fence = _safety.wrap_user_content(abstract_clean, "source_abstract")
        lines.append(f"[{i}]\nCLAIM:\n{claim_fence}\nABSTRACT:\n{abstract_fence}")
    return "\n\n".join(lines)


async def _assess_batch(client, batch: list, depth: int = 0, model: Optional[str] = None) -> dict:
    """Verdict objects for one batch, keyed by index within the batch. Items that come back without a
    verdict (an unparseable or truncated answer, a refusal, an API error) are asked again once, in two
    smaller batches, so one bad response does not blank eight citations. Never raises."""
    try:
        raw = await _anthropic_message(
            client,
            system=_ASSESS_SYSTEM,
            user_content=[{"type": "text", "text": _build_assess_prompt(batch)}],
            max_tokens=ASSESS_MAX_TOKENS,
            model=model or ASSESS_MODEL,
        )
        parsed = _parse_json_findings(raw)
        by_index = {int(o.get("index", -1)): o for o in parsed if isinstance(o, dict)}
    except Exception as e:
        # The items still fall back to "could not be completed" as before, but an LLM outage or a cost-ceiling stop
        # is no longer indistinguishable from a missing source in the log.
        logger.warning("citation audit: assessment of a batch of %d failed: %s: %s",
                       len(batch), type(e).__name__, str(e)[:160])
        by_index = {}
    missing = [i for i in range(len(batch)) if i not in by_index]
    if missing and depth == 0 and len(batch) > 1:
        sub = [batch[i] for i in missing]
        mid = (len(sub) + 1) // 2
        for offset, chunk in ((0, sub[:mid]), (mid, sub[mid:])):
            if chunk:
                for j, o in (await _assess_batch(client, chunk, depth=1, model=model)).items():
                    by_index[missing[offset + j]] = o
    return by_index


async def _verify_flagged(client, batch: list, by_index: dict) -> dict:
    """Second pass of the cascade: re-judge every item the first model did not call "Supported" with the
    stronger model, and let that verdict replace the first. If the stronger model gives no verdict for an
    item (error, refusal, truncation), the first model's verdict stands. No-op when both models are the same."""
    if not VERIFY_MODEL or VERIFY_MODEL == ASSESS_MODEL:
        return by_index
    flagged = [i for i, o in by_index.items()
               if isinstance(o, dict) and _clamp_verdict(o.get("verdict")) != "Supported" and 0 <= i < len(batch)]
    if not flagged:
        return by_index
    sub = [batch[i] for i in flagged]
    checked = await _assess_batch(client, sub, model=VERIFY_MODEL)
    merged = dict(by_index)
    for j, o in checked.items():
        if 0 <= j < len(flagged):
            merged[flagged[j]] = o
    return merged


async def assess_claims(client, pairs: list) -> list:
    """Assess (ClaimCitation, SourceAbstract) pairs into AuditFindings.

    Unavailable sources short-circuit to 'Source unavailable' with no LLM
    call. Available pairs are batched (ASSESS_BATCH_SIZE per call) to bound
    cost. Never raises; on an LLM/parse error the affected pairs fall back to
    'Source unavailable' so the run always completes.
    """
    findings: list[AuditFinding] = []
    assessable: list = []
    for claim, src in pairs:
        if src.status != "ok" or not src.text:
            findings.append(AuditFinding(
                claim_sentence=claim.claim_sentence,
                ref_key=src.ref_key or (claim.ref_keys[0] if claim.ref_keys else ""),
                verdict="Source unavailable",
                source_quote=None,
                rationale="No abstract could be retrieved for this source.",
                location=claim.location,
            ))
        else:
            assessable.append((claim, src))

    for start in range(0, len(assessable), ASSESS_BATCH_SIZE):
        batch = assessable[start:start + ASSESS_BATCH_SIZE]
        by_index = await _assess_batch(client, batch)
        by_index = await _verify_flagged(client, batch, by_index)
        for i, (claim, src) in enumerate(batch):
            o = by_index.get(i)
            if o is None:
                findings.append(AuditFinding(
                    claim_sentence=claim.claim_sentence, ref_key=src.ref_key,
                    verdict="Source unavailable",
                    rationale="Assessment could not be completed for this item.",
                    location=claim.location,
                ))
                continue
            findings.append(AuditFinding(
                claim_sentence=claim.claim_sentence,
                ref_key=src.ref_key,
                verdict=_clamp_verdict(o.get("verdict")),
                source_quote=o.get("source_quote") or None,
                rationale=(o.get("rationale") or "").strip(),
                location=claim.location,
            ))
    return findings


def _empty_audit() -> dict:
    return {"audited": 0, "skipped": 0,
            "by_verdict": {v: 0 for v in VERDICTS}, "findings": []}


async def run_citation_audit(client, structure) -> dict:
    """End-to-end deep citation audit. Returns a dict shaped for l2['audit'].

    {audited, skipped, by_verdict: {verdict: count}, findings: [dict]} where
    each finding is an AuditFinding.to_dict().
    Never raises — on any failure returns an empty audit so the surrounding
    review pipeline is unaffected.
    """
    try:
        claims = extract_claim_citations(structure)
        if not claims:
            return _empty_audit()
        ranked = rank_claims(claims)
        selected = ranked[:MAX_AUDIT_PAIRS]
        skipped = max(0, len(ranked) - len(selected))

        references = getattr(structure, "references", []) or []
        pairs: list = []
        for claim in selected:
            key = claim.ref_keys[0] if claim.ref_keys else ""
            ref = _resolve_ref(key, references) if key else None
            if ref is None:
                pairs.append((claim, SourceAbstract(ref_key=key, text=None,
                                                     status="unavailable")))
            else:
                pairs.append((claim, ref))

        # Fetch abstracts concurrently for the resolved refs, each reference once even when several selected
        # claims cite it. The per-API pacers keep the burst under the rate limits.
        fetches: dict[int, asyncio.Task] = {}

        async def _maybe_fetch(claim, ref_or_src):
            if isinstance(ref_or_src, SourceAbstract):
                return (claim, ref_or_src)
            key = claim.ref_keys[0] if claim.ref_keys else ""
            task = fetches.get(id(ref_or_src))
            if task is None:
                task = fetches[id(ref_or_src)] = asyncio.ensure_future(
                    fetch_source_abstract(client, key, ref_or_src))
            src = await task
            return (claim, dataclasses.replace(src, ref_key=key))

        fetched = await asyncio.gather(*[_maybe_fetch(c, r) for c, r in pairs])
        sources: dict[str, int] = {}
        for _, src in fetched:
            label = src.source if src.status == "ok" else "unavailable"
            sources[label] = sources.get(label, 0) + 1
        logger.info("citation audit fetch: claims=%d refs_fetched=%d sources=%s",
                    len(fetched), len(fetches), sources)

        findings = await assess_claims(client, list(fetched))

        by_verdict = {v: 0 for v in VERDICTS}
        for f in findings:
            by_verdict[f.verdict] = by_verdict.get(f.verdict, 0) + 1
        return {
            "audited": len(findings),
            "skipped": skipped,
            "by_verdict": by_verdict,
            "findings": [f.to_dict() for f in findings],
        }
    except Exception:
        logger.exception("run_citation_audit failed")
        return _empty_audit()
