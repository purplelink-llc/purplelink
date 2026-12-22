"""CrossRef keeps many subtitles in their own field. /validate-bib compared the cited title with the bare main title, so
the real XGBoost (0.30) and Optuna (0.18) papers were reported as errors (test of 2026-12-21)."""
import io
import sys
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import bibcheck  # noqa: E402

XGB = ("XGBoost", "A Scalable Tree Boosting System", "Chen, Tianqi and Guestrin, Carlos")
OPTUNA = ("Optuna", "A Next-generation Hyperparameter Optimization Framework",
          "Akiba, Takuya and Sano, Shotaro and Yanase, Toshihiko and Ohta, Takeru and Koyama, Masanori")
OTHERS = "Tervolund, Maris and Quennick, Odalie"


def _validate(monkeypatch, paper, *, title=None, author=None, record_subtitle=True):
    """Run one entry through the endpoint against a record shaped as CrossRef returns it."""
    from fastapi.testclient import TestClient

    import app as backend_app
    from latextools import papercheck as pc

    main, subtitle, authors = paper
    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)

    async def _fake_get(self, url, **kwargs):
        assert httpx.URL(str(url)).host == "api.crossref.org"
        wanted = kwargs["params"]["select"].split(",")
        record = {
            "title": [main], "DOI": "10.1145/1", "issued": {"date-parts": [[2016]]},
            "author": [dict(zip(("family", "given"), a.split(", "))) for a in authors.split(" and ")],
        }
        if record_subtitle:
            record["subtitle"] = [subtitle]
        # CrossRef returns only the fields asked for
        item = {k: v for k, v in record.items() if k in wanted}
        return httpx.Response(200, json={"message": {"items": [item]}}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    bib = (f"@inproceedings{{k,\n  author = {{{author or authors}}},\n  title = {{{title or f'{main}: {subtitle}'}}},\n"
           f"  booktitle = {{KDD}},\n  year = {{2016}},\n}}")
    resp = TestClient(backend_app.web.local()).post(
        "/validate-bib", files={"file": ("refs.bib", io.BytesIO(bib.encode()), "text/plain")},
        data={"check_crossref": "true"})
    assert resp.status_code == 200
    return resp.json()["entries"][0], resp.json()["corrected_bib"]


@pytest.mark.parametrize("paper", [XGB, OPTUNA])
@pytest.mark.parametrize("record_subtitle", [True, False])
def test_real_paper_with_its_subtitle_passes(monkeypatch, paper, record_subtitle):
    entry, corrected = _validate(monkeypatch, paper, record_subtitle=record_subtitle)
    assert entry["overall"] == "ok"
    assert entry["crossref_confidence"] == 1.0
    assert "CORRECTED from CrossRef" in corrected
    assert f"{{{paper[0]}: {paper[1]}}}" in corrected   # the subtitle survives the rewrite


def test_same_main_title_with_other_authors_is_flagged(monkeypatch):
    entry, _ = _validate(monkeypatch, XGB, author=OTHERS, record_subtitle=False)
    assert entry["overall"] == "error"
    assert entry["crossref_confidence"] < bibcheck.THRESHOLD_WARN


def test_right_title_with_other_authors_is_flagged(monkeypatch):
    entry, _ = _validate(monkeypatch, XGB, author=OTHERS)
    assert entry["overall"] == "warning" and entry["author_match"] == 0.0


@pytest.mark.parametrize("title,verdict", [
    ("XGBoost: A Scalable Gradient Boosting Library", "warning"),       # the altered entry of 2026-12-21, 0.77
    ("XGBoost: A Survey of Applications in Finance", "error"),
])
def test_altered_subtitle_is_flagged(monkeypatch, title, verdict):
    entry, corrected = _validate(monkeypatch, XGB, title=title)
    assert entry["overall"] == verdict
    assert entry["author_match"] == 1.0   # matching authors do not excuse a subtitle the record contradicts
    assert entry["crossref_title"] == "XGBoost: A Scalable Tree Boosting System"
    assert "CORRECTED" not in corrected


def test_citing_only_the_main_title_still_passes(monkeypatch):
    entry, _ = _validate(monkeypatch, XGB, title="XGBoost")
    assert entry["overall"] == "ok" and entry["crossref_title"] == "XGBoost"


def test_main_title_fallback_needs_a_subtitle_free_record_and_authors():
    cited, chen = "XGBoost: A Made-up Subtitle", ["Chen, Tianqi", "Guestrin, Carlos"]
    match = lambda found, sub="", by=XGB[2], who=chen: bibcheck.match_title(  # noqa: E731
        cited, found, sub, cited_authors=by, found_authors=who)
    assert match("XGBoost") == (1.0, "XGBoost", True)
    assert not match("XGBoost", "A Scalable Tree Boosting System")[2]
    assert not match("XGBoost: A Scalable Tree Boosting System")[2]
    assert not match("XGBoost", by="")[2]
    assert not match("XGBoost", who=None)[2]
    assert not match("XGBoost", by="Chen, Tianqi and Quennick, Odalie")[2]


def test_subtitle_already_in_the_title_is_not_joined_twice():
    full = "Optuna: A Next-generation Hyperparameter Optimization Framework"
    assert bibcheck.match_title(full, full, OPTUNA[1]) == (1.0, full, False)


def test_kept_title_is_not_escaped_again(monkeypatch):
    _, corrected = _validate(monkeypatch, XGB, title=r"{XGBoost}: Trees \& Boosting", record_subtitle=False)
    assert r"{{XGBoost}: Trees \& Boosting}" in corrected
