"""OpenAlex requests carry the API key from the scholarly-apis Modal secret (2026-12-02). Keyless OpenAlex is
capped at a $0.10 daily budget (about 1,000 requests) per IP. Without OPENALEX_API_KEY the request must be exactly
what it was before, so local runs and tests stay keyless."""
import asyncio
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import citation_audit as ca
from latextools.papercheck import PaperReference


class _Resp:
    status_code = 200
    headers = {}

    def json(self):
        return {"abstract_inverted_index": {"Deep": [0], "nets": [1]}, "title": "Deep nets"}


class _Client:
    def __init__(self):
        self.params = []

    async def get(self, url, **kwargs):
        self.params.append(dict(kwargs.get("params") or {}))
        return _Resp()


def _fetch(ref):
    client = _Client()
    got = asyncio.run(ca._openalex(client, ref))
    assert got is not None and got.status == "ok"
    return client.params


def test_doi_and_title_lookups_send_the_key(monkeypatch):
    monkeypatch.setattr(ca, "OPENALEX_MIN_INTERVAL", 0.0)
    monkeypatch.setenv("OPENALEX_API_KEY", "  test-key-123  ")
    by_doi = _fetch(PaperReference(raw="x", doi="10.1/abc"))
    by_title = _fetch(PaperReference(raw="x", title="Deep nets"))
    assert by_doi == [{"mailto": ca._MAILTO, "api_key": "test-key-123"}]
    assert by_title == [{"search": "Deep nets", "per-page": "1", "mailto": ca._MAILTO, "api_key": "test-key-123"}]


def test_without_the_key_requests_are_unchanged(monkeypatch):
    monkeypatch.setattr(ca, "OPENALEX_MIN_INTERVAL", 0.0)
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    assert _fetch(PaperReference(raw="x", doi="10.1/abc")) == [{"mailto": ca._MAILTO}]
    monkeypatch.setenv("OPENALEX_API_KEY", "   ")
    assert _fetch(PaperReference(raw="x", title="Deep nets")) == [
        {"search": "Deep nets", "per-page": "1", "mailto": ca._MAILTO}]


def test_paid_review_function_gets_the_secret():
    src = (BACKEND / "app.py").read_text()
    assert 'modal.Secret.from_name("scholarly-apis")' in src
    head = src.split("def paper_review_pipeline(", 1)[0].rsplit("@app.function(", 1)[1]
    assert "scholarly_apis_secret" in head
