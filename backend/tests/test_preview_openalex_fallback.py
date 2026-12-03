"""Free preview: references CrossRef gave no answer for get one more try at OpenAlex, inside the same time budget
and only after the CrossRef pass. The fallback only confirms: a match turns a reference "verified"; anything else
leaves it unchecked with reason "no_answer", as before. CrossRef "not found" answers are never retried.
"""
import asyncio
import time

import httpx

from latextools import preview
from latextools.papercheck import PaperReference

DOI_REF = PaperReference(raw="Smith, J. (2020). A study of things that matter a great deal. Journal of Things, 1, 1-2.",
                         title="A study of things that matter a great deal", doi="10.1234/things.2020.1")
TITLE_REF = PaperReference(raw="Lee, K. (2019). Another careful study of the same matters. Journal of Things, 2, 3-4.",
                           title="Another careful study of the same matters")
NO_TITLE_REF = PaperReference(raw="Lee K 2019 untitled entry with enough characters to be checked here")


def _run(handler, refs):
    calls = {"crossref": 0, "openalex": 0}

    async def routed(request):
        host = request.url.host
        if host == "api.openalex.org":
            calls["openalex"] += 1
        elif host in ("api.crossref.org", "doi.org"):
            calls["crossref"] += 1
        out = handler(request)
        if asyncio.iscoroutine(out):
            out = await out
        return out

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(routed)) as client:
            return await preview.check_references(client, refs)
    return asyncio.run(go()), calls


def _crossref_down_openalex(openalex):
    def handler(request):
        if request.url.host == "api.openalex.org":
            return openalex(request)
        raise httpx.ConnectError("crossref down", request=request)
    return handler


def _works(*titles, author="K. Lee"):
    return httpx.Response(200, json={"results": [
        {"id": "W1", "title": t, "authorships": [{"author": {"display_name": "Someone Else"}},
                                                 {"author": {"display_name": author}}]} for t in titles]})


def test_crossref_answers_means_no_openalex_call():
    def handler(request):
        if request.url.host == "api.crossref.org" and "/works/" in request.url.path:
            return httpx.Response(200, json={"message": {"title": [DOI_REF.title]}})
        if request.url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": [
                {"title": [TITLE_REF.title], "score": 100, "DOI": "10.1/x"}]}})
        raise AssertionError("unexpected host " + request.url.host)

    res, calls = _run(handler, [DOI_REF, TITLE_REF])
    assert [r["status"] for r in res] == ["verified", "verified"]
    assert calls["openalex"] == 0


def test_no_answer_rescued_by_openalex_title_search():
    res, calls = _run(_crossref_down_openalex(lambda r: _works("Unrelated thing", TITLE_REF.title)), [TITLE_REF])
    assert res[0] == {"status": "verified", "raw": TITLE_REF.raw}
    assert calls["openalex"] == 1


def test_no_answer_rescued_by_openalex_doi():
    def oa(request):
        assert "/works/https://doi.org/10.1234/things.2020.1" in request.url.path
        return httpx.Response(200, json={"id": "W2", "title": DOI_REF.title})

    res, _ = _run(_crossref_down_openalex(oa), [DOI_REF])
    assert res[0] == {"status": "verified", "raw": DOI_REF.raw}


def test_weak_openalex_match_stays_no_answer():
    res, calls = _run(_crossref_down_openalex(lambda r: _works("Another study")), [TITLE_REF])
    assert res[0]["status"] == "unchecked" and res[0]["reason"] == "no_answer"
    assert calls["openalex"] == 1


def test_openalex_doi_title_mismatch_never_flags():
    res, _ = _run(_crossref_down_openalex(
        lambda r: httpx.Response(200, json={"title": "Completely different paper about birds and rivers"})), [DOI_REF])
    assert res[0]["status"] == "unchecked" and res[0]["reason"] == "no_answer"


def test_openalex_errors_leave_no_answer_and_are_counted(caplog):
    for oa, failed in ((lambda r: httpx.Response(404, json={}), 1),   # DOI 404 is an answer; the search 404 is not
                       (lambda r: httpx.Response(403, json={}), 2),
                       (lambda r: httpx.Response(200, content=b"not json"), 2),
                       (lambda r: (_ for _ in ()).throw(httpx.ConnectError("oa down", request=r)), 2)):
        caplog.clear()
        with caplog.at_level("WARNING", logger="latextools.preview"):
            res, _ = _run(_crossref_down_openalex(oa), [DOI_REF, TITLE_REF])
        assert [(r["status"], r.get("reason")) for r in res] == [("unchecked", "no_answer")] * 2
        assert f"rescued 0 of 2 no-answer references, {failed} failed" in caplog.text


def test_crossref_not_found_is_never_retried():
    def handler(request):
        if request.url.host == "api.openalex.org":
            return _works(TITLE_REF.title)
        return httpx.Response(200, json={"message": {"items": []}})

    res, calls = _run(handler, [TITLE_REF])
    assert res[0]["status"] == "reference_not_found"
    assert calls["openalex"] == 0


def test_reference_without_title_or_doi_is_skipped():
    res, calls = _run(_crossref_down_openalex(lambda r: _works(NO_TITLE_REF.raw)), [NO_TITLE_REF])
    assert res[0]["reason"] == "no_answer"
    assert calls["openalex"] == 0


def test_spent_budget_makes_no_openalex_call():
    async def go():
        calls = []

        def oa(request):
            calls.append(request)
            return _works(TITLE_REF.title)

        async with httpx.AsyncClient(transport=httpx.MockTransport(oa)) as client:
            results = [preview.NO_ANSWER]
            loop = asyncio.get_running_loop()
            n = await preview._openalex_fallback(client, [TITLE_REF], results,
                                                 loop.time() + preview.OPENALEX_MIN_SECONDS_LEFT - 0.01)
        return n, results, calls

    n, results, calls = asyncio.run(go())
    assert n == 0 and results == [preview.NO_ANSWER] and calls == []


def test_fallback_is_cut_at_the_deadline(monkeypatch):
    monkeypatch.setattr(preview, "LOOKUP_BUDGET_SECONDS", 1.3)

    async def oa(request):
        await asyncio.sleep(2.0)
        return _works(TITLE_REF.title)

    def handler(request):
        if request.url.host == "api.openalex.org":
            return oa(request)
        raise httpx.ConnectError("crossref down", request=request)

    t0 = time.monotonic()
    res, _ = _run(handler, [TITLE_REF])
    assert time.monotonic() - t0 < 1.9
    assert res[0]["reason"] == "no_answer"


def test_longer_openalex_title_is_not_a_match():
    # The cited title sits inside a longer, different OpenAlex title: half of that title is not in the reference.
    longer = TITLE_REF.title + ": revisited with novel sensors drones satellites"
    res, _ = _run(_crossref_down_openalex(lambda r: _works(longer)), [TITLE_REF])
    assert res[0]["reason"] == "no_answer"


def test_title_guess_per_style():
    g = preview._title_guess
    # IEEE/ACM capitals, author-first: the parser leaves .title empty for these.
    assert g("GOODFELLOW, I. J., SHLENS, J., AND SZEGEDY, C. Explaining and harnessing adversarial examples. "
             "arXiv preprint arXiv:1412.6572 (2014).") == "Explaining and harnessing adversarial examples"
    # ICML natbib, with a line-break hyphen.
    assert g("Kurakin, A., Goodfellow, I., and Bengio, S. Adversar- ial examples in the physical world. arXiv "
             "preprint arXiv:1607.02533, 2016a.") == "Adversarial examples in the physical world"
    # APA: the venue tail after the title is dropped, a "?" inside the title kept.
    assert g("Ariely, D., Bracha, A., and Meier, S. (2009). Doing good or doing well? Image motivation and "
             "monetary incentives in behaving prosocially. Am. Econ. Rev. 99, 544-555.") == (
        "Doing good or doing well? Image motivation and monetary incentives in behaving prosocially")
    # Quoted chapter title.
    assert g("Chen, S., and Chaiken, S. (1999). \u201cThe heuristic-systematic model in its broader context\u201d "
             "in Dual-process theories.") == "The heuristic-systematic model in its broader context"
    assert g("Lee K 2019 untitled entry with enough characters") == ""


def test_untitled_ieee_reference_is_rescued_by_guess():
    ref = PaperReference(raw="HINTON, G., VINYALS, O., AND DEAN, J. Distilling the knowledge in a neural network. "
                             "arXiv preprint arXiv:1503.02531 (2015).")
    seen = []

    def oa(request):
        seen.append(request.url.params.get("search"))
        return _works("Distilling the Knowledge in a Neural Network", author="Geoffrey E. Hinton")

    res, _ = _run(_crossref_down_openalex(oa), [ref])
    assert seen == ["Distilling the knowledge in a neural network"]
    assert res[0]["status"] == "verified"


def test_quoted_phrase_naming_another_work_is_not_verified():
    # Negative control: the reference quotes a famous title, and OpenAlex returns that famous work. Both title checks
    # pass; the first author (Rao) is not among its authors, so the reference stays unchecked.
    ref = PaperReference(raw="Rao, P. (2021). Notes on \u201cattention is all you need\u201d in industry practice. "
                             "Journal of Applied Things, 3, 1-9.")
    res, calls = _run(_crossref_down_openalex(lambda r: _works("Attention Is All You Need", author="Ashish Vaswani")),
                      [ref])
    assert calls["openalex"] == 1
    assert res[0]["reason"] == "no_answer"


def test_first_author_surname_and_match():
    assert preview._first_author_surname("SZEPESVA\u0301RI, C. Title") == "szepesvari"
    assert preview._first_author_surname("Warde-Farley, D. and Bengio, Y.") == "wardefarley"
    assert preview._author_matches({"authorships": [{"author": {"display_name": "David Warde-Farley"}}]},
                                   "wardefarley")
    assert not preview._author_matches({"authorships": [{"author": {"display_name": "Kim Leeds"}}]}, "lee")
    assert not preview._author_matches({"authorships": []}, "lee")
