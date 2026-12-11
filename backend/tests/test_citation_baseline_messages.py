"""Citation tools: a throttled or timed-out Crossref lookup is not reported as the visitor's mistake, and unreadable
BibTeX gets a message about BibTeX (2026-12-11 baseline against live Crossref)."""
import asyncio

import pytest

from latextools import citation_check as cc


def test_unclosed_bibtex_gets_a_bibtex_message():
    with pytest.raises(cc.InputError, match="none could be read"):
        cc.parse_references("@article{broken,\n author={Smith, J.,\n title={Unclosed brace,\n year=2020\n")


def test_plain_text_without_years_keeps_the_generic_message():
    with pytest.raises(cc.InputError, match="No references found"):
        cc.parse_references("just some words without any reference shape")


def test_good_bibtex_still_parses():
    refs, _ = cc.parse_references("@article{k,author={A, B},title={A study of things},year={2020},doi={10.1/abcd1234}}")
    assert [r.key for r in refs] == ["k"]


def test_failure_notes_separate_unknown_dois_from_unanswered_lookups():
    notes = cc.bibtex_failure_notes([
        {"doi": "10.1/ok", "status": "ok", "bibtex": "@x{}"},
        {"doi": "10.9/nope", "status": "not_found", "bibtex": None},
        {"doi": "10.2/busy", "status": "error", "bibtex": None},
    ])
    text = " ".join(notes)
    assert "No BibTeX for: 10.9/nope. They may be mistyped" in text
    assert "Crossref did not answer for: 10.2/busy" in text and "10.2/busy. They may" not in text
    assert cc.bibtex_failure_notes([{"doi": "10.1/ok", "status": "ok", "bibtex": "@x{}"}]) == []


class _Resp:
    def __init__(self, code, text=""):
        self.status_code, self.text = code, text


@pytest.mark.parametrize("code", [429, 503])
def test_a_throttled_crossref_reads_as_error_not_not_found(monkeypatch, code):
    async def fake(client, url, **kw):
        return _Resp(code)
    monkeypatch.setattr(cc, "crossref_get", fake)
    out = asyncio.run(cc.bibtex_for_dois(None, ["10.1038/nature14539"]))
    assert out[0]["status"] == "error"


def test_a_timeout_reads_as_error_not_not_found(monkeypatch):
    async def fake(client, url, **kw):
        raise TimeoutError
    monkeypatch.setattr(cc, "crossref_get", fake)
    assert asyncio.run(cc.bibtex_for_dois(None, ["10.1/x"]))[0]["status"] == "error"


def test_throttled_reference_check_is_lookup_failed_not_not_found(monkeypatch):
    async def fake_json(client, url, params, headers=None, retries=1):
        return 429, None
    monkeypatch.setattr(cc, "_get_json", fake_json)
    async def no_s2(self, ref):
        return None
    monkeypatch.setattr(cc.Lookups, "s2_search", no_s2)
    refs, _ = cc.parse_references("Smith, A. (2020). A study of things that exist. Journal of Things, 3(1), 1-9.")
    res = asyncio.run(cc.check_references(None, refs))
    assert res[0]["status"] == "lookup_failed"


def test_throttled_retraction_lookup_is_lookup_failed(monkeypatch):
    async def fake_json(client, url, params, headers=None, retries=1):
        return 429, None
    monkeypatch.setattr(cc, "_get_json", fake_json)
    out = asyncio.run(cc.retractions_for_dois(None, ["10.1038/nature14539"]))
    assert out[0]["status"] == "lookup_failed"
