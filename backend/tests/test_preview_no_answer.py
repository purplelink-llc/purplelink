"""Free preview: references left unchecked because CrossRef gave no answer, or the time budget ran out, are counted
in a note instead of reading the same as a preprint CrossRef does not index.

Live probe 2026-12-02: CrossRef answered 429 to part of the burst, and 1 of 48 (IEEE), 2 of 34 (ICML) and 4 of 60
(APA) references came back plain "unchecked" with nothing saying why.
"""
import asyncio

import httpx

from latextools import preview
from latextools.papercheck import PaperReference

DOI_REF = PaperReference(raw="Smith, J. (2020). A study of things that matter a great deal. Journal of Things, 1, 1-2.",
                         title="A study of things that matter a great deal", doi="10.1234/things.2020.1")
TITLE_REF = PaperReference(raw="Lee, K. (2019). Another careful study of the same matters. Journal of Things, 2, 3-4.",
                           title="Another careful study of the same matters")
ARXIV_REF = PaperReference(raw="Doe, A. Preprint on things. arXiv preprint arXiv:2101.00001, 2021.",
                           title="Preprint on things", arxiv_id="2101.00001")


def _run(handler, refs):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await preview.check_references(client, refs)
    return asyncio.run(go())


def _down(request):
    raise httpx.ConnectError("crossref down", request=request)


def test_no_answer_is_tagged_on_both_lookup_paths():
    res = _run(_down, [DOI_REF, TITLE_REF])
    assert [r["status"] for r in res] == ["unchecked", "unchecked"]
    assert [r.get("reason") for r in res] == ["no_answer", "no_answer"]


def test_out_of_time_is_tagged(monkeypatch):
    monkeypatch.setattr(preview, "LOOKUP_BUDGET_SECONDS", 0.05)

    async def slow(request):
        await asyncio.sleep(1.0)
        return httpx.Response(200, json={"message": {"items": []}})

    res = _run(slow, [TITLE_REF])
    assert res[0]["status"] == "unchecked" and res[0]["reason"] == "out_of_time"


def test_unindexed_miss_has_no_reason():
    def empty(request):
        return httpx.Response(200, json={"message": {"items": []}})

    res = _run(empty, [ARXIV_REF])
    assert res[0]["status"] == "unchecked" and "reason" not in res[0]


class _S:
    n_references_total = 3
    page_count = 4


def test_note_only_when_something_got_no_answer():
    plain = [{"status": "verified", "raw": "a"}, {"status": "unchecked", "raw": "b"},
             {"status": "verified", "raw": "c"}]
    out = preview.build_response(_S(), plain, [])
    assert out["notes"] == []
    assert out["counts"]["unchecked"] == 1

    failed = [{"status": "verified", "raw": "a"}, {"status": "unchecked", "reason": "no_answer", "raw": "b"},
              {"status": "unchecked", "reason": "out_of_time", "raw": "c"}]
    out2 = preview.build_response(_S(), failed, [])
    assert out2["counts"] == {**out["counts"], "checked": 1, "verified": 1, "unchecked": 2}
    assert out2["notes"] == ["Of the unchecked references, 1 got no answer from CrossRef and 1 was not reached in "
                             "the time limit. Running the check again in a few minutes usually covers them."]
