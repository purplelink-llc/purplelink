"""/validate-bib's CrossRef check goes through papercheck.crossref_get (2026-12-02). One unpaced gather of every
entry's title search drew 429s and left 47 of 50 entries of a real .bib silently unchecked."""
import io
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

BIB = "\n\n".join(
    f"@article{{k{i},\n  author = {{Smith, Ann}},\n  title = {{A study of thing number {i}}},\n"
    f"  journal = {{J}},\n  year = {{2020}},\n}}" for i in range(6)
)


class _FakeDict:
    def __init__(self):
        self._data = {}

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __setitem__(self, key, value):
        self._data[key] = value


def test_crossref_check_is_paced_and_survives_429s(monkeypatch):
    from fastapi.testclient import TestClient

    import app as backend_app
    from latextools import papercheck as pc

    monkeypatch.setattr(backend_app, "rate_dict", _FakeDict())
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)
    state = {"calls": 0, "in_flight": 0, "peak": 0}

    async def _fake_get(self, url, **kwargs):
        import asyncio

        assert httpx.URL(str(url)).host == "api.crossref.org"
        state["calls"] += 1
        state["in_flight"] += 1
        state["peak"] = max(state["peak"], state["in_flight"])
        await asyncio.sleep(0.01)
        state["in_flight"] -= 1
        req = httpx.Request("GET", url)
        if state["calls"] % 2:   # every other request is throttled, as CrossRef does under a burst
            return httpx.Response(429, headers={"retry-after": "0"}, request=req)
        title = kwargs["params"]["query.bibliographic"]
        return httpx.Response(200, json={"message": {"items": [{"title": [title], "DOI": "10.1/x"}]}}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    client = TestClient(backend_app.web.local())
    resp = client.post(
        "/validate-bib",
        files={"file": ("refs.bib", io.BytesIO(BIB.encode()), "text/plain")},
        data={"check_crossref": "true"},
    )
    assert resp.status_code == 200
    entries = resp.json()["entries"]
    assert len(entries) == 6
    assert all(e["crossref_confidence"] == 1.0 for e in entries)
    assert state["peak"] <= pc.CROSSREF_MAX_IN_FLIGHT
