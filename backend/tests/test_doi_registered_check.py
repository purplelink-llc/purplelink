"""A DOI is registered when doi.org redirects it (2026-12-02). Walking on to the publisher read 22 of 45 registered
DOIs in one reference list as dead: SAGE, Wiley, INFORMS, MISQ, OUP and others answer a HEAD from a server with 403.
Paid layer 2 reported them as dead_doi and the BibTeX validator as "DOI: DEAD (HTTP 403)"."""
import asyncio
import inspect
import sys
from pathlib import Path
from urllib.parse import urlparse

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import papercheck as pc


class _Resp:
    def __init__(self, code, location=None, payload=None):
        self.status_code = code
        self.headers = {"location": location} if location else {}
        self._payload = payload or {}

    def json(self):
        return self._payload


class _Client:
    """HEAD answers by host: doi.org from `doi`, every other host 403 (a publisher bot wall)."""

    def __init__(self, doi):
        self.doi = list(doi)
        self.heads = []

    async def head(self, url, **kwargs):
        assert kwargs.get("follow_redirects") is False
        host = urlparse(url).hostname
        self.heads.append(host)
        if host in pc._DOI_HOSTS:
            return self.doi.pop(0)
        return _Resp(403)

    async def get(self, url, **kwargs):   # the CrossRef retraction lookup
        return _Resp(200, payload={"message": {"title": ["A paper"]}})


def _pins(monkeypatch):
    def fake_pin(url):
        host = urlparse(url).hostname or ""
        return None if host.startswith("169.254.") else (url, {}, {})
    monkeypatch.setattr(pc, "_pin_public_address", fake_pin)
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)


def _lookup(client):
    return asyncio.run(pc._crossref_lookup(client, pc.PaperReference(raw="x", doi="10.25300/MISQ/2014/38.2.04")))


def test_doi_org_redirect_to_a_walled_publisher_is_verified(monkeypatch):
    _pins(monkeypatch)
    client = _Client([_Resp(302, "https://misq.umn.edu/x")])
    out = _lookup(client)
    assert out["status"] == "verified"
    assert client.heads == ["doi.org"]            # the publisher page is never requested


def test_redirects_within_doi_org_are_still_walked(monkeypatch):
    _pins(monkeypatch)
    client = _Client([_Resp(301, "https://doi.org/10.25300/misq/2014/38.2.04"), _Resp(302, "https://misq.umn.edu/x")])
    assert _lookup(client)["status"] == "verified"
    assert client.heads == ["doi.org", "doi.org"]


def test_unregistered_doi_is_still_dead(monkeypatch):
    _pins(monkeypatch)
    out = _lookup(_Client([_Resp(404)]))
    assert out["status"] == "dead_doi" and out["http_status"] == 404


def test_doi_org_throttled_or_down_is_not_a_dead_doi(monkeypatch):
    _pins(monkeypatch)
    for code in (429, 503):
        assert _lookup(_Client([_Resp(code)]))["status"] == "network_error"


def test_unsafe_redirect_target_still_fails_without_being_requested(monkeypatch):
    _pins(monkeypatch)
    client = _Client([_Resp(302, "http://169.254.169.254/latest/meta-data/")])
    assert _lookup(client)["status"] == "network_error"
    assert client.heads == ["doi.org"]


def test_bib_validator_stops_at_doi_org_too():
    import app as backend_app

    src = inspect.getsource(backend_app.web.get_raw_f())
    start = src.index("async def _doi_check")
    body = src[start:src.index("async def _crossref_check", start)]
    assert "stop_off_doi_org=True" in body and "_doi_unreachable" in body
