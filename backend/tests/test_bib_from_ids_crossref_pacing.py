"""/bib-from-ids fetches BibTeX through papercheck.crossref_get (2026-12-02). Fetching every DOI at once drew 429s
and returned 24-32 of 45 real DOIs as "error"."""
import asyncio
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def test_doi_bibtex_is_paced_and_survives_429s(monkeypatch):
    from fastapi.testclient import TestClient

    import app as backend_app
    from latextools import papercheck as pc

    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)
    state = {"calls": 0, "in_flight": 0, "peak": 0}

    async def _fake_get(self, url, **kwargs):
        assert httpx.URL(str(url)).host == "api.crossref.org"
        state["calls"] += 1
        state["in_flight"] += 1
        state["peak"] = max(state["peak"], state["in_flight"])
        await asyncio.sleep(0.01)
        state["in_flight"] -= 1
        req = httpx.Request("GET", url)
        if state["calls"] % 2:   # every other request is throttled, as CrossRef does under a burst
            return httpx.Response(429, headers={"retry-after": "0"}, request=req)
        return httpx.Response(200, text="@article{x, title={T}}", request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    client = TestClient(backend_app.web.local())
    resp = client.post("/bib-from-ids", data={"ids": "\n".join(f"10.1000/test{i}" for i in range(6))})
    assert resp.status_code == 200
    entries = resp.json()["entries"]
    assert [e["status"] for e in entries] == ["ok"] * 6
    assert state["peak"] <= pc.CROSSREF_MAX_IN_FLIGHT
