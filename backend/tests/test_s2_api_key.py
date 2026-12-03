"""Semantic Scholar API key (2026-12-02). Keyless, S2 search answered 429 to 6 of 6 requests even 3 s apart, so the
Citation MCP latched S2 off after one 429 and the validator checked 2 of 50 entries. With S2_API_KEY (scholarly-apis
Modal secret) search goes through one pacer at the key's 1 request per second and retries 429s. Keyless, every
caller does exactly what it did before. The paid audit's /paper/{id} fetch stays keyless: there the public pool
answered 20/20 while keyed drew 23 429s."""
import asyncio
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import citation_audit as ca
from latextools import citation_check as cc
from latextools import papercheck as pc
from latextools.papercheck import PaperReference


def _fast(monkeypatch):
    monkeypatch.setattr(pc, "S2_KEYED_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)


_real_sleep = asyncio.sleep


async def _no_sleep(delay, *a, **k):
    await _real_sleep(0)


class _S2:
    """Fake api.semanticscholar.org search: answers 429 to the first `throttle` calls. Records headers and peak load."""

    def __init__(self, throttle=0, papers=None, crossref_status=200, crossref_items=None):
        self.throttle, self.papers = throttle, papers or []
        self.crossref_status, self.crossref_items = crossref_status, crossref_items or []
        self.s2_headers, self.in_flight, self.peak = [], 0, 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.semanticscholar.org":
            self.s2_headers.append(dict(request.headers))
            if self.throttle > 0:
                self.throttle -= 1
                return httpx.Response(429, headers={"retry-after": "0"})
            return httpx.Response(200, json={"data": self.papers})
        if request.url.path == "/works":
            return httpx.Response(self.crossref_status, json={"message": {"items": self.crossref_items}})
        return httpx.Response(404)


def _check(text, fake):
    refs, _ = cc.parse_references(text)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)) as c:
            lk = cc.Lookups(c)
            return [await cc.check_reference(lk, r) for r in refs], lk
    return asyncio.run(go())


REF = "Nguyen (2023). Quantum gradient descent for protein folding in noisy lattices. J. Imag., 4, 1."
PAPER = {"title": "Quantum gradient descent for protein folding in noisy lattices", "year": 2023,
         "authors": [{"name": "Linh Nguyen"}], "externalIds": {}}


def test_key_helper_trims_and_defaults_to_keyless(monkeypatch):
    monkeypatch.delenv("S2_API_KEY", raising=False)
    assert pc.s2_api_key() == ""
    monkeypatch.setenv("S2_API_KEY", "  abc123  ")
    assert pc.s2_api_key() == "abc123"


def test_keyed_get_sends_the_key_one_request_at_a_time(monkeypatch):
    _fast(monkeypatch)
    state = {"now": 0, "peak": 0, "headers": []}

    class _Client:
        async def get(self, url, headers=None, **kw):
            state["headers"].append(headers)
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
            await _real_sleep(0.005)
            state["now"] -= 1
            return httpx.Response(200)

    async def go():
        await asyncio.gather(*[pc.s2_keyed_get(_Client(), "https://api.semanticscholar.org/x", key="K",
                                               headers={"User-Agent": "ua"}) for _ in range(6)])
    asyncio.run(go())
    assert state["peak"] == 1
    assert all(h == {"User-Agent": "ua", "x-api-key": "K"} for h in state["headers"])


def test_mcp_search_keyed_retries_a_429_and_does_not_switch_s2_off(monkeypatch):
    _fast(monkeypatch)
    monkeypatch.setenv("S2_API_KEY", "K")
    fake = _S2(throttle=1, papers=[PAPER])
    (r,), lk = _check(REF, fake)
    assert r["status"] == "found" and r["matched_source"] == "semantic_scholar"
    assert [h.get("x-api-key") for h in fake.s2_headers] == ["K", "K"]
    # retries exhausted: the entry is unanswered by S2, but S2 stays on for the next one
    fake2 = _S2(throttle=cc.S2_KEYED_RETRIES + 1, papers=[PAPER])
    (r2,), lk2 = _check(REF, fake2)
    assert lk2.s2_down is False and r2["status"] != "found"


def test_mcp_search_keyless_is_unchanged(monkeypatch):
    _fast(monkeypatch)
    monkeypatch.delenv("S2_API_KEY", raising=False)
    fake = _S2(throttle=1, papers=[PAPER])
    (r,), lk = _check(REF, fake)
    assert lk.s2_down is True                       # one 429 still latches the keyless public pool off
    assert len(fake.s2_headers) == 1 and "x-api-key" not in fake.s2_headers[0]


def test_crossref_unanswered_and_s2_empty_is_lookup_failed_not_not_found(monkeypatch):
    _fast(monkeypatch)
    monkeypatch.setattr(pc, "CROSSREF_RETRIES", 0)
    monkeypatch.setenv("S2_API_KEY", "K")
    (r,), _ = _check(REF, _S2(crossref_status=429, papers=[]))
    assert r["status"] == "lookup_failed"
    assert any("Crossref could not be reached" in n and "Semantic Scholar found nothing" in n for n in r["notes"])
    # Crossref answering with nothing is still a real not_found
    (r2,), _ = _check(REF, _S2(crossref_status=200, papers=[]))
    assert r2["status"] == "not_found"


def test_paid_audit_abstract_fetch_stays_keyless(monkeypatch):
    _fast(monkeypatch)
    monkeypatch.setattr(ca, "S2_MIN_INTERVAL", 0.0)
    monkeypatch.setenv("S2_API_KEY", "K")
    seen = []

    class _Client:
        async def get(self, url, **kw):
            seen.append(kw.get("headers"))
            return httpx.Response(200, json={"abstract": "Text.", "title": "T"}, request=httpx.Request("GET", url))

    got = asyncio.run(ca._semantic_scholar(_Client(), PaperReference(raw="x", doi="10.1/a")))
    assert got is not None and got.status == "ok"
    assert seen == [None]


def test_validate_bib_sends_the_key_with_per_request_turns(monkeypatch):
    import app as backend_app

    _fast(monkeypatch)
    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setenv("S2_API_KEY", "K")
    seen = []
    orig_get = httpx.AsyncClient.get

    async def _fake_get(self, url, **kwargs):
        if httpx.URL(str(url)).host != "api.semanticscholar.org":
            return await orig_get(self, url, **kwargs)
        seen.append((kwargs.get("headers") or {}).get("x-api-key"))
        return httpx.Response(200, json={"data": [{"title": kwargs["params"]["query"], "year": 2020, "authors": []}]},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    bib = "\n\n".join(f"@article{{k{i},\n  author = {{Smith, Ann}},\n  title = {{Study number {i}}},\n"
                      f"  journal = {{J}},\n  year = {{2020}},\n}}" for i in range(4))

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=backend_app.web.local()), base_url="http://t") as c:
            return await c.post("/validate-bib", files={"file": ("r.bib", bib.encode(), "text/plain")},
                                data={"check_s2": "true", "check_crossref": "false"})
    r = asyncio.run(go())
    assert r.status_code == 200
    assert seen == ["K"] * 4
    assert all(e["s2_confidence"] == 1.0 for e in r.json()["entries"])
