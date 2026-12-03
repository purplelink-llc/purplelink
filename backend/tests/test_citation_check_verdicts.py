"""citation_check verdicts (2026-12-02, live 100-reference run on two DSS reference lists).

- Stewart (1995), a much-cited CMAJ review, came back likely_hallucinated: CMAJ 1995 has no DOIs, so Crossref's best
  hit was a 2024 paper, and Semantic Scholar was throttled (429), so it was never asked. "Invented" now needs both
  indexes to have answered; with one, a weak match is needs_review.
- Fang (2014, MISQ) came back needs_review with its own DOI: the reference cites the main title, the record adds the
  subtitle, and whole-title word overlap scored 0.535. The main title (before the colon) now counts, unless the
  cited title has a different subtitle of its own ("Doctor-patient communication: a review" is not "...: An
  Overview").
"""
import asyncio
from urllib.parse import unquote

import httpx

from latextools import citation_check as cc

STEWART = ("Stewart (1995). Effective physician-patient communication and health outcomes: a review, CMAJ. "
           "Can. Med. Assoc. J., 152, 1423.")
WEAK = [{"DOI": "10.1080/10410236.2024.2406114",
         "title": ["Pathways Linking Online Physician–Patient Communication to Health Outcomes"],
         "author": [{"given": "Lijuan", "family": "Chen"}], "issued": {"date-parts": [[2024]]}}]

FANG = ("Fang (2014). Trust, satisfaction, and online repurchase intention. MIS Q., 38, 407. "
        "https://doi.org/10.25300/MISQ/2014/38.2.04")
FANG_WORK = {"DOI": "10.25300/misq/2014/38.2.04",
             "title": ["Trust, Satisfaction, and Online Repurchase Intention: The Moderating Role of Perceived "
                       "Effectiveness of E-Commerce Institutional Mechanisms1"],
             "author": [{"given": "Yulin", "family": "Fang"}], "issued": {"date-parts": [[2014]]}}


def handler(s2_status=200, search_items=(), works=None):
    works = works or {}

    def h(request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.host == "api.semanticscholar.org":
            return httpx.Response(s2_status, json={"data": []})
        path = unquote(url.path)
        if path == "/works":
            return httpx.Response(200, json={"message": {"items": list(search_items)}})
        doi = path.split("/works/", 1)[1].lower()
        return httpx.Response(200, json={"message": works[doi]}) if doi in works else httpx.Response(404)
    return h


def check(text, h):
    refs, _ = cc.parse_references(text)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(h)) as c:
            return await cc.check_references(c, refs)
    return asyncio.run(go())[0]


def test_weak_match_with_semantic_scholar_throttled_is_needs_review():
    r = check(STEWART, handler(s2_status=429, search_items=WEAK))
    assert r["status"] == "needs_review"
    assert any("Semantic Scholar could not be searched" in n for n in r["notes"])
    assert not any("exists before citing" in n for n in r["notes"])


def test_weak_match_with_both_indexes_answering_is_still_likely_hallucinated():
    r = check(STEWART, handler(s2_status=200, search_items=WEAK))
    assert r["status"] == "likely_hallucinated"


def test_unregistered_doi_needs_both_indexes_before_it_reads_invented():
    bib = "@article{k, title={Invented study of nothing in particular}, author={A, B}, year={2022}, doi={10.9999/fake.123}}"
    assert check(bib, handler(s2_status=200))["status"] == "likely_hallucinated"
    r = check(bib, handler(s2_status=429))
    assert r["status"] == "not_found" and any("not registered" in n for n in r["notes"])
    assert not any("fabricated DOI" in n for n in r["notes"])


def test_cited_main_title_without_subtitle_is_found():
    r = check(FANG, handler(works={"10.25300/misq/2014/38.2.04": FANG_WORK}))
    assert r["status"] == "found" and r["match_score"] == 1.0


def test_main_title_rules():
    ref = cc.Reference(index=1, raw="Ha (2010). Doctor-patient communication: a review. Ochsner J., 10, 38.")
    # the cited subtitle differs, so the shared main title does not make it the same work
    assert cc.title_score(ref, "Doctor-Patient Communication: An Overview") < 1.0
    # a pasted reference with no parsed title matches on the main title alone
    bare = cc.Reference(index=1, raw=FANG)
    assert cc.title_score(bare, FANG_WORK["title"][0]) == 1.0
    # a short main title is too generic to count
    short = cc.Reference(index=1, raw="Smith (2020). Deep learning. Some Journal, 1, 2.")
    assert cc.title_score(short, "Deep learning: a survey of everything") < 1.0
    # BibTeX: main title counts only when the cited title has no subtitle of its own
    bib = cc.Reference(index=1, raw="", title="Trust, satisfaction, and online repurchase intention", from_bibtex=True)
    assert cc.title_score(bib, FANG_WORK["title"][0]) == 1.0
    bib2 = cc.Reference(index=1, raw="", title="Doctor-patient communication: a review", from_bibtex=True)
    assert cc.title_score(bib2, "Doctor-Patient Communication: An Overview") < 0.95
