"""A reference may read "dead DOI" (free preview) or "not found" (citation check) only after a completed title
search. With the DOI unknown to CrossRef and doi.org and the title search throttled, it stays unchecked.

Live 2026-12-03 (APA, 60 references): three real Elsevier DOIs split at a PDF line end ("10.1016/j. jesp.2008.04.010")
read "dead_doi" on runs where the title second chance drew a 429, and "verified" on the others.
"""
import asyncio

import httpx
import pytest

from latextools import citation_check as cc
from latextools import papercheck as pc
from latextools import preview
from latextools.papercheck import PaperReference

RAW = ("Forgas, J. P., and East, R. (2008). On being happy and gullible: mood effects on skepticism and the "
       "detection of deception. J. Exp. Soc. Psychol. 44, 1362-1367. doi: 10.1016/j. jesp.2008.04.010")
SPLIT = PaperReference(raw=RAW, doi="10.1016/j")


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)


def _handler(search):
    """CrossRef and doi.org do not know the DOI; `search` answers the title search."""
    def handler(request):
        host, path = request.url.host, request.url.path
        if host == "doi.org":
            return httpx.Response(404)
        if host == "api.crossref.org" and path.rstrip("/").endswith("/works"):
            return search(request)
        if host == "api.crossref.org":
            return httpx.Response(404)
        if host == "api.semanticscholar.org":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404)   # OpenAlex fallback: no match
    return handler


def _throttled(request):
    return httpx.Response(429, headers={"retry-after": "0"})


def _server_error(request):
    return httpx.Response(503, headers={"retry-after": "0"})


def _nothing(request):
    return httpx.Response(200, json={"message": {"items": []}})


def _preview(handler):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await preview.check_references(client, [SPLIT])
    return asyncio.run(go())[0]


def _citation_check(handler, text=RAW):
    refs, _ = cc.parse_references(text)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await cc.check_references(client, refs)
    return asyncio.run(go())[0]


@pytest.mark.parametrize("search", [_throttled, _server_error], ids=["429", "503"])
def test_preview_throttled_second_chance_is_unchecked_not_dead(search):
    res = _preview(_handler(search))
    assert res["status"] == "unchecked"
    assert res.get("reason") == "no_answer"


def test_preview_second_chance_that_errors_is_unchecked_not_dead():
    def boom(request):
        raise httpx.ReadTimeout("slow", request=request)
    res = _preview(_handler(boom))
    assert (res["status"], res.get("reason")) == ("unchecked", "no_answer")


def test_preview_completed_search_that_finds_nothing_still_says_dead():
    res = _preview(_handler(_nothing))
    assert res["status"] == "dead_doi"


@pytest.mark.parametrize("search", [_throttled, _server_error], ids=["429", "503"])
def test_citation_check_throttled_search_with_unknown_doi_is_lookup_failed(search):
    res = _citation_check(_handler(search))
    assert res["status"] == "lookup_failed"
    assert any("not registered with Crossref" in n for n in res["notes"])


def test_citation_check_completed_searches_with_unknown_doi_still_flag_it():
    res = _citation_check(_handler(_nothing))
    assert res["status"] in ("not_found", "likely_hallucinated")
