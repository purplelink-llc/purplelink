"""Requests share crossref_get's pacer in turn (2026-12-02). With no per-request cap, a 5-entry /validate-bib
started 1 s after a 100-entry one waited 62.5 s; with REQUEST_CROSSREF_IN_FLIGHT it took 7 s."""
import asyncio
import sys
import time
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _bib(n, tag):
    return "\n\n".join(
        f"@article{{{tag}{i},\n  author = {{Smith, Ann}},\n  title = {{Study {tag} number {i}}},\n"
        f"  journal = {{J}},\n  year = {{2020}},\n}}" for i in range(n)
    )


def test_small_request_is_not_stuck_behind_a_large_one(monkeypatch):
    import app as backend_app
    from latextools import papercheck as pc

    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.02)
    orig_get = httpx.AsyncClient.get

    async def _fake_get(self, url, **kwargs):
        if "api.crossref.org" != httpx.URL(str(url)).host:
            return await orig_get(self, url, **kwargs)
        await asyncio.sleep(0.01)
        title = kwargs["params"]["query.bibliographic"]
        return httpx.Response(200, json={"message": {"items": [{"title": [title], "DOI": "10.1/x"}]}},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    asgi = backend_app.web.local()

    async def post(text, delay):
        await asyncio.sleep(delay)
        started = time.monotonic()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi), base_url="http://t") as c:
            r = await c.post("/validate-bib", files={"file": ("r.bib", text.encode(), "text/plain")},
                             data={"check_crossref": "true"})
        assert r.status_code == 200
        assert all(e["crossref_confidence"] == 1.0 for e in r.json()["entries"])
        return time.monotonic() - started

    async def both():
        return await asyncio.gather(post(_bib(60, "big"), 0), post(_bib(3, "small"), 0.1))

    big, small = asyncio.run(both())
    assert small < big / 3, (small, big)
