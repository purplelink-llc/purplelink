"""Free preview: lookups start DOI first, then indexed-looking titles, then preprints and web pages, so a cut at
LOOKUP_BUDGET_SECONDS falls on the references a CrossRef miss could not judge anyway. Results stay in reference order,
and with no cut the requests and verdicts are the same as before (only the start order moved).
"""
import asyncio

import pytest

from latextools import preview
from latextools.papercheck import PaperReference


def _ref(i, kind):
    words = f"reference number {i} about careful measurement of many things"
    if kind == "doi":
        return PaperReference(raw=f"A. Author, \"{words},\" J. Things, 2020.", title=words, doi=f"10.1234/t.{i}")
    if kind == "arxiv":
        return PaperReference(raw=f"A. Author, \"{words},\" arXiv preprint arXiv:2001.0{i:04d}, 2020.")
    if kind == "web":
        return PaperReference(raw=f"A. Author, \"{words},\" 2020. [Online]. Available: https://example.org/{i}")
    return PaperReference(raw=f"A. Author, \"{words},\" in Proc. Conf. Things, 2020, pp. 1-2.")


# Reference-list order mixes the three kinds, as real lists do.
KINDS = ["arxiv", "title", "web", "doi", "title", "arxiv", "title", "doi", "web", "title"]
REFS = [_ref(i, k) for i, k in enumerate(KINDS)]


def _run(monkeypatch, refs, *, budget, step=0.05):
    started = []

    async def fake_lookup(client, ref):
        started.append(ref)
        await asyncio.sleep(step)
        return {"status": "verified", "seen": ref.raw}

    monkeypatch.setattr(preview, "_check_doi", fake_lookup)
    monkeypatch.setattr(preview, "_check_title", fake_lookup)
    monkeypatch.setattr(preview, "LOOKUP_CONCURRENCY", 1)
    monkeypatch.setattr(preview, "LOOKUP_BUDGET_SECONDS", budget)

    async def no_fallback(*a, **k):
        return 0
    monkeypatch.setattr(preview, "_openalex_fallback", no_fallback)
    return asyncio.run(preview.check_references(None, refs)), started


def test_priority_groups():
    assert [preview._lookup_priority(r) for r in REFS] == [2, 1, 2, 0, 1, 2, 1, 0, 2, 1]


def test_start_order_is_doi_then_indexed_titles_then_preprints_and_web_pages_stable_within_groups(monkeypatch):
    _results, started = _run(monkeypatch, REFS, budget=5.0, step=0.0)
    expect = [i for k in ("doi", "title") for i, kk in enumerate(KINDS) if kk == k] + \
             [i for i, kk in enumerate(KINDS) if kk in ("arxiv", "web")]
    assert [REFS.index(r) for r in started] == expect


def test_results_stay_in_reference_order(monkeypatch):
    results, _started = _run(monkeypatch, REFS, budget=5.0, step=0.0)
    assert [r["raw"] for r in results] == [r.raw for r in REFS]
    assert all(r["seen"] == ref.raw for r, ref in zip(results, REFS))


def test_a_cut_falls_on_preprints_and_web_pages_first(monkeypatch):
    # One lookup at a time, 0.05 s each, 0.33 s budget: six lookups finish, four are cut.
    results, _started = _run(monkeypatch, REFS, budget=0.33)
    cut = [KINDS[i] for i, r in enumerate(results) if r.get("reason") == "out_of_time"]
    done = [KINDS[i] for i, r in enumerate(results) if r["status"] == "verified"]
    assert sorted(done) == ["doi", "doi", "title", "title", "title", "title"]
    assert sorted(cut) == ["arxiv", "arxiv", "web", "web"]


@pytest.mark.parametrize("kind", ["doi", "title", "arxiv"])
def test_single_kind_lists_keep_their_order(monkeypatch, kind):
    refs = [_ref(i, kind) for i in range(5)]
    _results, started = _run(monkeypatch, refs, budget=5.0, step=0.0)
    assert started == refs
