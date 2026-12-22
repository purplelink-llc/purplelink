"""A poor Semantic Scholar search hit must not overrule an entry that CrossRef confirms by the entry's own DOI.

S2 has no record for 10.1038/nature14539, so "Deep learning" (LeCun, Bengio, Hinton) went to the title search, got an
nnU-Net paper at 26% and was reported as an error (test of 2026-12-22). Scores and years below are the ones recorded
in that run."""
import io
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import bibcheck  # noqa: E402

DOI = "10.1038/nature14539"
AUTHORS = "LeCun, Yann and Bengio, Yoshua and Hinton, Geoffrey"
OTHERS = "Tervolund, Maris and Quennick, Odalie"
NNUNET = {"title": "nnU-Net: a self-configuring method for deep learning-based biomedical image segmentation",
          "year": 2020, "authors": [{"name": "Fabian Isensee"}], "venue": "Nature Methods"}


def _cr(title="Deep learning", doi=DOI, authors=AUTHORS, subtitle=None, year=2015):
    item = {"title": [title], "DOI": doi, "issued": {"date-parts": [[year]]},
            "author": [dict(zip(("family", "given"), a.split(", "))) for a in authors.split(" and ")]}
    if subtitle:
        item["subtitle"] = [subtitle]
    return item


def _validate(monkeypatch, *, title="Deep learning", author=AUTHORS, year=2015, doi=DOI, record=None, s2=(NNUNET,),
              check_crossref="true"):
    """One entry through the endpoint: CrossRef answers *record*, the S2 batch knows nothing, S2 search answers *s2*."""
    from fastapi.testclient import TestClient

    import app as backend_app
    from latextools import papercheck as pc

    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "S2_KEYLESS_INTERVAL", 0.0)
    monkeypatch.delenv("S2_API_KEY", raising=False)

    async def _get(self, url, **kwargs):
        if httpx.URL(str(url)).host == "api.crossref.org":
            body = {"message": {"items": [record or _cr()]}}
        else:
            body = {"data": list(s2)}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    async def _post(self, url, **kwargs):
        return httpx.Response(200, json=[None] * len(kwargs["json"]["ids"]), request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", _get)
    monkeypatch.setattr(httpx.AsyncClient, "post", _post)
    doi_line = f"  doi = {{{doi}}},\n" if doi else ""
    bib = (f"@article{{k,\n  author = {{{author}}},\n  title = {{{title}}},\n  journal = {{Nature}},\n"
           f"  year = {{{year}}},\n{doi_line}}}")
    resp = TestClient(backend_app.web.local()).post(
        "/validate-bib", files={"file": ("refs.bib", io.BytesIO(bib.encode()), "text/plain")},
        data={"check_crossref": check_crossref, "check_s2": "true"})
    assert resp.status_code == 200
    return resp.json()["entries"][0], resp.json()["annotated_bib"]


def test_confirmed_entry_ignores_an_unrelated_search_hit(monkeypatch):
    entry, annotated = _validate(monkeypatch)
    assert entry["overall"] == "ok"
    assert entry["year_mismatch"] is False   # the hit's 2020 belongs to the other paper
    assert entry["s2_set_aside"] is True
    assert [entry[k] for k in ("s2_confidence", "s2_title", "s2_year", "s2_authors")] == [None] * 4
    assert "S2: no matching record" in annotated


def test_confirmed_entry_ignores_an_empty_search(monkeypatch):
    entry, _ = _validate(monkeypatch, s2=())
    assert entry["overall"] == "ok" and entry["s2_set_aside"] is True


def test_doi_case_does_not_matter(monkeypatch):
    entry, _ = _validate(monkeypatch, doi=DOI.upper())
    assert entry["overall"] == "ok"


def test_wrong_year_on_a_confirmed_entry_still_warns(monkeypatch):
    entry, _ = _validate(monkeypatch, year=1995)
    assert entry["overall"] == "warning" and entry["year_mismatch"] is True


def test_borrowed_doi_is_flagged(monkeypatch):
    # CrossRef's title search finds another record, not the one the DOI belongs to.
    entry, _ = _validate(monkeypatch, title="Sparse Memory Routing in Clinical Text Models", author=OTHERS,
                         record=_cr("Mathematics As Text", doi="10.1108/other", authors="Meaney, Tamsin", year=2004))
    assert entry["overall"] == "error" and entry["s2_set_aside"] is False


def test_matching_record_under_another_doi_confirms_nothing(monkeypatch):
    entry, _ = _validate(monkeypatch, record=_cr(doi="10.1108/other"))
    assert entry["overall"] == "error" and entry["s2_confidence"] < bibcheck.THRESHOLD_WARN


def test_wrong_authors_on_a_real_doi_stay_flagged(monkeypatch):
    entry, _ = _validate(monkeypatch, author=OTHERS)
    assert entry["overall"] == "error" and entry["s2_set_aside"] is False


def test_altered_subtitle_on_a_real_doi_stays_flagged(monkeypatch):
    record = _cr("XGBoost", subtitle="A Scalable Tree Boosting System")
    entry, _ = _validate(monkeypatch, title="XGBoost: A Scalable Gradient Boosting Library", record=record)
    assert entry["crossref_confidence"] < bibcheck.THRESHOLD_OK
    assert entry["overall"] == "error" and entry["s2_set_aside"] is False


def test_subtitle_crossref_cannot_check_is_not_confirmed(monkeypatch):
    # The record has no subtitle at all, so only the main title matched and S2 is the one other source.
    entry, _ = _validate(monkeypatch, title="XGBoost: A Scalable Gradient Boosting Library", record=_cr("XGBoost"))
    assert entry["overall"] == "error" and entry["s2_set_aside"] is False


def test_entry_without_a_doi_is_unchanged(monkeypatch):
    entry, _ = _validate(monkeypatch, doi="")
    assert entry["overall"] == "error" and entry["s2_set_aside"] is False


def test_without_the_crossref_check_nothing_is_set_aside(monkeypatch):
    entry, _ = _validate(monkeypatch, check_crossref="false")
    assert entry["overall"] == "error" and entry["s2_set_aside"] is False


def test_a_good_hit_is_kept(monkeypatch):
    hit = {"title": "Deep learning", "year": 2015, "authors": [{"name": "Y. LeCun"}]}
    entry, _ = _validate(monkeypatch, s2=(hit,))
    assert entry["s2_confidence"] == 1.0 and entry["s2_set_aside"] is False
