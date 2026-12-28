"""A reference whose title the parser cannot read is still looked up.

Most reference styles put the year last ("A. Author. Title. Venue, 2019."). The parser only reads a title that follows
the year, so those references used to come back "no_identifier" without any request being sent, and the report still
counted them as checked."""
import asyncio

import pytest

from latextools import papercheck as pc

RAW = ("[BNK+21] Gagan Bansal, Besmira Nushi, and Ece Kamar. Is the most accurate ai the best team- mate? Optimizing AI "
       "for teamwork. In Proceedings of the AAAI Conference on Artificial Intelligence, 2021.")
HIT = {"title": ["Is the Most Accurate AI the Best Teammate? Optimizing AI for Teamwork"], "DOI": "10.1609/x",
       "author": [{"family": "Bansal"}], "type": "proceedings-article"}


class Resp:
    def __init__(self, items, status=200):
        self.status_code, self._items = status, items

    def json(self):
        return {"message": {"items": self._items}}


@pytest.fixture
def look(monkeypatch):
    def run(raw, items, status=200, arxiv_status=404):
        asked = []

        async def get(client, url, **kw):
            asked.append(kw["params"]["query.bibliographic"])
            return Resp(items, status)

        async def doi(client, d, **kw):
            asked.append(d)
            return Resp([], arxiv_status)

        monkeypatch.setattr(pc, "crossref_get", get)
        monkeypatch.setattr(pc, "_resolve_doi_redirects_safely", doi)
        ref = pc._parse_reference(raw)
        assert not ref.title and not ref.doi
        return asyncio.run(pc._crossref_lookup(None, ref)), asked
    return run


def test_reference_without_a_readable_title_is_sent_to_crossref(look):
    out, asked = look(RAW, [{"title": ["Something Else Entirely About Teams"]}, HIT])
    assert out["status"] == "matched" and out["found_doi"] == "10.1609/x"
    assert len(asked) == 1 and "Optimizing AI" in asked[0] and "BNK" not in asked[0]


def test_retraction_is_reported_for_such_a_reference(look):
    hit = {**HIT, "updated-by": [{"type": "retraction", "DOI": "10.1609/r", "updated": {"date-parts": [[2022, 1, 1]]}}]}
    out, _ = look(RAW, [hit])
    assert out["status"] == "matched" and out["retraction"]


@pytest.mark.parametrize("item", [
    {"title": ["ArXiv preprint server clamps down on AI slop"], "author": [{"family": "Bansal"}]},
    {**HIT, "author": [{"family": "Somebody"}]},                                       # same title, other people
    {"title": ["Proceedings of the AAAI Conference on Artificial Intelligence"]},      # the venue, not the paper
    {"title": ["Teamwork"], "author": [{"family": "Bansal"}]},
    {"title": ["Artificial Intelligence"], "author": [{"family": "Bansal"}]},
    {"title": [""]}, {"title": None, "author": None},
])
def test_a_different_work_is_not_a_match(look, item):
    out, _ = look(RAW, [item])
    assert out["status"] == "not_in_crossref" and "found_doi" not in out


@pytest.mark.parametrize("cite", ["arXiv preprint arXiv:2110.15943, 2021.", "CoRR, abs/2110.15943, 2021."])
def test_arxiv_preprint_crossref_does_not_hold(look, cite):
    raw = "S. Min and M. Lewis. Metaicl: Learning to learn in context. " + cite
    out, asked = look(raw, [], arxiv_status=302)
    assert out["status"] == "verified" and out["method"] == "arxiv"
    assert "2110.15943" not in asked[0] and asked[1] == "10.48550/arXiv.2110.15943"
    assert look(raw, [], arxiv_status=404)[0]["status"] == "not_in_crossref"


def test_no_answer_is_not_a_problem_with_the_reference(look):
    out, _ = look(RAW, [], status=429)
    assert out["status"] in pc._L2_UNREACHABLE


def test_the_report_says_what_a_miss_means(look, monkeypatch):
    look(RAW, [])
    l2 = asyncio.run(pc.run_layer_2_citations(None, [pc._parse_reference(RAW)]))
    assert l2["checked"] == 1 and "not evidence" in l2["note"]
    assert "not evidence" in pc._more_reference_problems(l2["issues"])
    assert "not evidence" not in pc._more_reference_problems([{"raw": "x", "status": "dead_doi"}])


def test_a_title_read_together_with_its_venue_still_matches(monkeypatch):
    """The parser reads "Gender bias in coreference resolution. In Proceedings of the 2018 Conference" as the title,
    which scored as a weak match against the right record and was reported as a problem."""
    raw = ("Rudinger, R. and Van Durme, B. (2018). Gender bias in coreference resolution. In Proceedings of the 2018 "
           "Conference of the North American Chapter. ACL.")
    ref = pc._parse_reference(raw)
    assert "Proceedings" in ref.title
    hit = {"title": ["Gender Bias in Coreference Resolution"], "DOI": "10.1/g", "author": [{"family": "Rudinger"}]}

    async def get(client, url, **kw):
        return Resp([hit])

    monkeypatch.setattr(pc, "crossref_get", get)
    assert asyncio.run(pc._crossref_lookup(None, ref))["status"] == "matched"
    hit["author"] = [{"family": "Other"}]
    assert asyncio.run(pc._crossref_lookup(None, ref))["status"] == "weak_match"
