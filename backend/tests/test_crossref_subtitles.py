"""CrossRef keeps many subtitles in their own field. The citation checker, Paper Review and its free preview compared
references with the bare main title, so the real XGBoost and Optuna papers scored 0.14 to 0.49 (live run of
2026-12-22). The same fault in /validate-bib is covered by test_validate_bib_subtitles.py."""
import asyncio

import httpx
import pytest

from latextools import bibcheck, citation_check as cc, papercheck as pc, paperreview_extras as pre, preview

XGB = {"title": ["XGBoost"], "subtitle": ["A Scalable Tree Boosting System"], "DOI": "10.1145/2939672.2939785",
       "author": [{"family": "Chen", "given": "Tianqi"}, {"family": "Guestrin", "given": "Carlos"}],
       "issued": {"date-parts": [[2016, 8, 13]]}}
OPTUNA = {"title": ["Optuna"], "subtitle": ["A Next-generation Hyperparameter Optimization Framework"],
          "DOI": "10.1145/3292500.3330701",
          "author": [{"family": "Akiba", "given": "Takuya"}, {"family": "Sano", "given": "Shotaro"}],
          "issued": {"date-parts": [[2019, 7, 25]]}}
PAPERS = pytest.mark.parametrize("paper", [XGB, OPTUNA], ids=["xgboost", "optuna"])
OTHERS = [{"family": "Tervolund", "given": "Maris"}, {"family": "Quennick", "given": "Odalie"}]
ALTERED = pytest.mark.parametrize("subtitle", ["A Scalable Gradient Boosting Library",
                                               "A Survey of Applications in Finance"])


@pytest.fixture(autouse=True)
def no_pacing(monkeypatch):
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)


def without_subtitle(record):
    return {k: v for k, v in record.items() if k != "subtitle"}


def run(record, call):
    """Await call(client) against a CrossRef that holds one record. A search returns only the fields in "select";
    a DOI lookup returns the whole record. Semantic Scholar answers with nothing."""
    def answer(request):
        if request.url.host == "api.semanticscholar.org":
            return httpx.Response(200, json={"data": []})
        assert request.url.host == "api.crossref.org"
        if request.url.path != "/works":
            return httpx.Response(200, json={"message": record})
        wanted = request.url.params["select"].split(",")
        return httpx.Response(200, json={"message": {"items": [{k: v for k, v in record.items() if k in wanted}]}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            return await call(client)
    return asyncio.run(go())


def title_of(paper, subtitle=None):
    return f"{paper['title'][0]}: {subtitle or paper['subtitle'][0]}"


def bib(paper, title=None, authors=None, doi=False):
    people = " and ".join(f"{a['family']}, {a['given']}" for a in authors or paper["author"])
    return (f"@inproceedings{{k, title={{{title or title_of(paper)}}}, author={{{people}}}, "
            f"year={{{paper['issued']['date-parts'][0][0]}}}" + (f", doi={{{paper['DOI']}}}" if doi else "") + "}")


def apa(paper, title=None, authors=None, year=None):
    people = ", & ".join(f"{a['family']}, {a['given'][0]}." for a in authors or paper["author"])
    return f"{people} ({year or paper['issued']['date-parts'][0][0]}). {title or title_of(paper)}. In Proceedings of KDD."


def year_last(paper, title=None, authors=None):
    people = " and ".join(f"{a['given'][0]}. {a['family']}" for a in authors or paper["author"])
    return f"{people}. {title or title_of(paper)}. In Proceedings of KDD, {paper['issued']['date-parts'][0][0]}."


def check(record, text):
    refs, _ = cc.parse_references(text)
    return run(record, lambda c: cc.check_references(c, refs))[0]


def review(record, raw, title=""):
    """With *title* the title search runs, without it the search for the whole reference."""
    return run(record, lambda c: pc._crossref_lookup(c, pc.PaperReference(raw=raw, title=title)))


def free_preview(record, raw, title=""):
    return run(record, lambda c: preview._check_title(c, pc.PaperReference(raw=raw, title=title)))


def gap(record, hint):
    return run(record, lambda c: pre._verify_gap_candidate(c, {"candidate_title_hint": hint}))["verification"]


# ---------------------------------------------------------------- the real papers


@PAPERS
@pytest.mark.parametrize("style", [bib, apa, year_last, lambda p: bib(p, doi=True)], ids=["bib", "apa", "last", "doi"])
def test_checker_finds_the_real_paper(paper, style):
    r = check(paper, style(paper))
    assert (r["status"], r["match_score"], r["matched_title"]) == ("found", 1.0, title_of(paper))
    assert r["mismatches"] == [] and r["notes"] == []


@PAPERS
def test_paper_review_matches_the_real_paper(paper):
    r = review(paper, apa(paper), title_of(paper))
    assert (r["status"], r["method"], r["confidence"], r["found_title"]) == ("matched", "title", 1.0, title_of(paper))
    r = review(paper, year_last(paper))
    assert (r["status"], r["method"], r["found_title"]) == ("matched", "reference", title_of(paper))


def test_paper_review_matches_when_the_cited_year_is_off_by_one():
    """The one-word title needed the exact year as well, so this real paper was a weak match."""
    assert review(XGB, apa(XGB, year=2017), title_of(XGB))["status"] == "matched"


@PAPERS
def test_gap_check_and_preview_confirm_the_real_paper(paper):
    assert gap(paper, title_of(paper)) == {"status": "confirmed_exists", "confidence": 1.0,
                                           "found_title": title_of(paper), "found_doi": paper["DOI"]}
    for title in ("", title_of(paper)):
        assert free_preview(paper, apa(paper), title)["status"] == "verified"


# ---------------------------------------------------------------- other authors


@pytest.mark.parametrize("record", [XGB, without_subtitle(XGB)], ids=["subtitle", "bare"])
def test_other_authors_are_flagged(record):
    r = check(record, bib(XGB, authors=OTHERS))
    assert r["status"] != "found" or [m["field"] for m in r["mismatches"]] == ["authors"]
    assert review(record, apa(XGB, authors=OTHERS), title_of(XGB))["status"] == "weak_match"
    assert review(record, year_last(XGB, authors=OTHERS))["status"] == "not_in_crossref"


def test_main_title_fallback_in_the_checker_needs_the_authors():
    bare = without_subtitle(XGB)
    assert check(bare, bib(XGB))["status"] == "found"
    assert check(bare, bib(XGB, authors=OTHERS))["match_score"] < cc.THRESHOLD_WARN


# ---------------------------------------------------------------- altered subtitles


@ALTERED
@pytest.mark.parametrize("style", [bib, apa, year_last])
def test_checker_flags_an_altered_subtitle(subtitle, style):
    r = check(XGB, style(XGB, title_of(XGB, subtitle)))
    assert r["status"] != "found" and r["match_score"] < cc.THRESHOLD_OK
    assert r["matched_title"] == title_of(XGB)


def test_checker_does_not_excuse_an_altered_subtitle_on_a_longer_main_title():
    record = {**XGB, "title": ["Doctor-Patient Communication"], "subtitle": ["An Overview of Forty Years of Research"]}
    r = check(record, apa(XGB, "Doctor-patient communication: a meta-analysis"))
    assert r["match_score"] < cc.THRESHOLD_OK
    assert check(record, apa(XGB, "Doctor-patient communication"))["status"] == "found"


@ALTERED
def test_paper_review_and_preview_flag_an_altered_subtitle(subtitle):
    title = title_of(XGB, subtitle)
    r = review(XGB, apa(XGB, title), title)
    assert r["status"] == "weak_match" and r["found_title"] == title_of(XGB)
    assert review(XGB, year_last(XGB, title))["status"] == "not_in_crossref"
    for parsed in ("", title, f"{title}. In Proceedings of KDD"):
        assert free_preview(XGB, apa(XGB, title), parsed)["status"] != "verified"
    assert gap(XGB, title)["status"] == "weak_match"


# ---------------------------------------------------------------- what must not change


def test_citing_only_the_main_title_still_matches():
    assert check(XGB, bib(XGB, "XGBoost"))["matched_title"] == "XGBoost"
    assert check(XGB, bib(XGB, "XGBoost"))["status"] == "found"
    for title in ("", "XGBoost", "XGBoost. In Proceedings of KDD"):
        r = review(XGB, apa(XGB, "XGBoost"), title)
        assert r["status"] == "matched" and r["found_title"] == "XGBoost"
    assert gap(XGB, "XGBoost")["status"] == "confirmed_exists"


def test_a_subtitle_broken_across_lines_still_matches():
    assert review(XGB, year_last(XGB, "XGBoost: A Scal- able Tree Boost- ing System"))["status"] == "matched"


@pytest.mark.parametrize("subtitle", [None, [], [""], ["A Scalable Tree Boosting System"]])
def test_blank_or_repeated_subtitle_changes_nothing(subtitle):
    record = {**XGB, "title": [title_of(XGB)], "subtitle": subtitle}
    assert check(record, bib(XGB))["matched_title"] == title_of(XGB)
    assert review(record, apa(XGB), title_of(XGB))["found_title"] == title_of(XGB)
    assert gap(record, title_of(XGB))["found_title"] == title_of(XGB)


def test_gives_own_subtitle():
    own = bibcheck.gives_own_subtitle
    assert own("{XGBoost}: A Survey", "XGBoost") and own("Is it so?: a study", "Is It So?")
    assert not own("XGBoost. In Proceedings: KDD", "XGBoost")
    assert not own("LightXGBoost: A Survey", "XGBoost") and not own("XGBoost:", "XGBoost") and not own("x: y", "")


# ---------------------------------------------------------------- the preview's DOI check


def by_doi(record, title, raw=None):
    raw = raw or f"{apa(XGB, title)} https://doi.org/{XGB['DOI']}"
    return run(record, lambda c: preview._check_doi(c, pc.PaperReference(raw=raw, title=title, doi=XGB["DOI"])))


@ALTERED
def test_preview_doi_check_flags_an_altered_subtitle(subtitle):
    title = title_of(XGB, subtitle)
    assert by_doi(XGB, title) == {"status": "weak_match", "found_title": title_of(XGB), "doi": XGB["DOI"]}
    # Without a subtitle on the record there is nothing to compare with, and the DOI does lead to this title.
    assert by_doi(without_subtitle(XGB), title)["status"] == "verified"


@pytest.mark.parametrize("title", [
    title_of(XGB), "XGBoost", "XGBoost: a scalable tree boost- ing system", "XGBoost: A ScalableTree Boosting System",
])
def test_preview_doi_check_verifies_the_real_reference(title):
    assert by_doi(XGB, title)["status"] == "verified"


def test_preview_doi_check_still_reports_another_paper():
    assert by_doi({**XGB, "title": ["Attention Is All You Need"], "subtitle": []}, title_of(XGB))["status"] == "doi_mismatch"
