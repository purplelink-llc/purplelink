"""Reference lookups that fail for upstream reasons (429/5xx, network, LLM error) still return None / fall back as
before, but now say so in the log, so an outage is not read as "no abstract" or "not retracted"."""
import asyncio
import logging
from types import SimpleNamespace

import pytest

from latextools import citation_audit as ca
from latextools import papercheck as pc


class Resp:
    def __init__(self, status, body=None):
        self.status_code = status
        self._body = body or {}

    def json(self):
        return self._body


REF = SimpleNamespace(doi="10.1/x", title="A study", arxiv_id="")


def _patch_all(monkeypatch, fn):
    monkeypatch.setattr(ca, "_openalex_get", fn)
    monkeypatch.setattr(ca, "_s2_get", fn)
    monkeypatch.setattr(ca, "crossref_get", fn)


@pytest.mark.parametrize("fetch,source", [(ca._openalex, "openalex"), (ca._semantic_scholar, "semantic_scholar"),
                                           (ca._crossref_abstract, "crossref")])
def test_abstract_5xx_and_errors_are_logged(monkeypatch, caplog, fetch, source):
    async def five(*a, **k):
        return Resp(503)
    _patch_all(monkeypatch, five)
    with caplog.at_level(logging.WARNING, logger=ca.logger.name):
        assert asyncio.run(fetch(None, REF)) is None
    assert f"{source} abstract lookup answered 503" in caplog.text

    caplog.clear()

    async def boom(*a, **k):
        raise TimeoutError("slow")
    _patch_all(monkeypatch, boom)
    with caplog.at_level(logging.WARNING, logger=ca.logger.name):
        assert asyncio.run(fetch(None, REF)) is None
    assert f"{source} abstract lookup failed: TimeoutError" in caplog.text


def test_abstract_404_stays_quiet(monkeypatch, caplog):
    async def nf(*a, **k):
        return Resp(404)
    _patch_all(monkeypatch, nf)
    with caplog.at_level(logging.WARNING, logger=ca.logger.name):
        assert asyncio.run(ca._crossref_abstract(None, REF)) is None
    assert caplog.text == ""


def test_assess_batch_llm_failure_is_logged(monkeypatch, caplog):
    async def fail(*a, **k):
        raise RuntimeError("overloaded")
    monkeypatch.setattr(ca, "_anthropic_message", fail)
    monkeypatch.setattr(ca, "_build_assess_prompt", lambda batch: "prompt")
    batch = [("claim", SimpleNamespace(text="abstract", source="openalex"))]
    with caplog.at_level(logging.WARNING, logger=ca.logger.name):
        asyncio.run(ca._assess_batch(None, batch, depth=1))
    assert "assessment of a batch of 1 failed: RuntimeError" in caplog.text


def test_retraction_lookup_failure_is_logged(monkeypatch, caplog):
    async def five(*a, **k):
        return Resp(502)
    monkeypatch.setattr(pc, "crossref_get", five)
    with caplog.at_level(logging.WARNING, logger=pc.logger.name):
        assert asyncio.run(pc._crossref_work_retraction(None, "10.1/x")) is None
    assert "retraction check: CrossRef answered 502" in caplog.text

    caplog.clear()

    async def boom(*a, **k):
        raise ConnectionError("reset")
    monkeypatch.setattr(pc, "crossref_get", boom)
    with caplog.at_level(logging.WARNING, logger=pc.logger.name):
        assert asyncio.run(pc._crossref_work_retraction(None, "10.1/x")) is None
    assert "retraction check: CrossRef lookup failed (ConnectionError)" in caplog.text
