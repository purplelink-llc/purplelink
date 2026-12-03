"""Keyless Semantic Scholar search (2026-12-02). Without S2_API_KEY the public pool answered 2 of 50 in a burst
from /validate-bib and drew 48 429s. Keyless searches now share one pacer per process (papercheck.s2_keyless_get:
one at a time, no retry), and the validator stops asking S2 after the first 429 in a request, as the Citation MCP
already did. A throttled entry stays unchecked (s2_confidence None), never "not found". Answered searches give
exactly the result the old unpaced client.get gave."""
import asyncio
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import citation_check as cc
from latextools import papercheck as pc

_real_sleep = asyncio.sleep


async def _no_sleep(delay, *a, **k):
    await _real_sleep(0)


def _fast(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)
    monkeypatch.delenv("S2_API_KEY", raising=False)


PAPERS = [
    {"title": "Quantum gradient descent for protein folding in noisy lattices", "year": 2023,
     "authors": [{"name": "Linh Nguyen"}], "venue": "J. Imag.", "externalIds": {"DOI": "10.1/q"}},
    {"title": "Another paper", "year": 2019, "authors": [], "venue": "", "externalIds": {}},
]


def test_keyless_get_is_one_at_a_time_without_retry_or_key(monkeypatch):
    _fast(monkeypatch)
    state = {"now": 0, "peak": 0, "calls": 0, "headers": []}

    class _Client:
        async def get(self, url, headers=None, **kw):
            state["calls"] += 1
            state["headers"].append(headers)
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
            await _real_sleep(0.005)
            state["now"] -= 1
            return httpx.Response(429, headers={"retry-after": "0"})

    async def go():
        return await asyncio.gather(*[pc.s2_keyless_get(_Client(), "https://api.semanticscholar.org/x",
                                                        headers={"User-Agent": "ua"}) for _ in range(5)])
    got = asyncio.run(go())
    assert state["peak"] == 1
    assert state["calls"] == 5                      # a 429 is handed back, not retried
    assert all(r.status_code == 429 for r in got)
    assert all(h == {"User-Agent": "ua"} for h in state["headers"])


def test_keyless_get_spaces_requests_by_the_interval(monkeypatch):
    monkeypatch.setattr(pc, "S2_KEYLESS_INTERVAL", 0.05)
    starts = []

    class _Client:
        async def get(self, url, **kw):
            starts.append(asyncio.get_running_loop().time())
            return httpx.Response(200)

    async def go():
        await asyncio.gather(*[pc.s2_keyless_get(_Client(), "https://api.semanticscholar.org/x") for _ in range(3)])
    asyncio.run(go())
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert all(g >= 0.045 for g in gaps), gaps


def _old_keyless_json(client, params):
    """The pre-pacer keyless request, kept here as the reference for 'answered results are unchanged'."""
    return cc._get_json(client, cc.S2_SEARCH, params, {"User-Agent": cc.USER_AGENT}, retries=0)


def test_mcp_keyless_answer_is_identical_to_the_unpaced_request(monkeypatch):
    _fast(monkeypatch)
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"data": PAPERS})

    params = {"query": "quantum gradient", "fields": "title,authors,year,venue,externalIds", "limit": "3"}

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await _old_keyless_json(c, params), await cc._s2_keyless_json(c, params)
    old, new = asyncio.run(go())
    assert old == new and new[0] == 200
    assert str(seen[0].url) == str(seen[1].url)
    assert seen[0].headers.get("user-agent") == seen[1].headers.get("user-agent") == cc.USER_AGENT
    assert "x-api-key" not in seen[1].headers


def test_mcp_keyless_429_is_unavailable_and_switches_s2_off(monkeypatch):
    _fast(monkeypatch)
    calls = []

    def handler(request):
        if request.url.host == "api.semanticscholar.org":
            calls.append(request)
            return httpx.Response(429)
        return httpx.Response(200, json={"message": {"items": []}})

    refs, _ = cc.parse_references("Nguyen (2023). Quantum gradient descent for protein folding in noisy lattices. "
                                  "J. Imag., 4, 1.")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            lk = cc.Lookups(c)
            return await lk.s2_search(refs[0]), lk
    got, lk = asyncio.run(go())
    assert got is None and lk.s2_down is True and len(calls) == 1


def _validate(monkeypatch, s2_status_for_call):
    import app as backend_app

    monkeypatch.setattr(backend_app, "rate_dict", {})
    calls = []
    orig_get = httpx.AsyncClient.get

    async def _fake_get(self, url, **kwargs):
        if httpx.URL(str(url)).host != "api.semanticscholar.org":
            return await orig_get(self, url, **kwargs)
        calls.append(kwargs.get("headers"))
        status = s2_status_for_call(len(calls))
        body = {"data": [{"title": kwargs["params"]["query"], "year": 2020, "authors": [{"name": "Ann Smith"}]}]}
        return httpx.Response(status, json=body if status == 200 else {}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    bib = "\n\n".join(f"@article{{k{i},\n  author = {{Smith, Ann}},\n  title = {{Study number {i}}},\n"
                      f"  journal = {{J}},\n  year = {{2020}},\n}}" for i in range(6))

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=backend_app.web.local()), base_url="http://t") as c:
            return await c.post("/validate-bib", files={"file": ("r.bib", bib.encode(), "text/plain")},
                                data={"check_s2": "true", "check_crossref": "false"})
    r = asyncio.run(go())
    assert r.status_code == 200
    return r.json()["entries"], calls


def test_validate_bib_keyless_answers_are_unchanged(monkeypatch):
    _fast(monkeypatch)
    entries, calls = _validate(monkeypatch, lambda n: 200)
    assert len(calls) == 6 and all(not h or "x-api-key" not in h for h in calls)
    assert [(e["s2_confidence"], e["s2_title"], e["s2_year"], e["author_match"]) for e in entries] == \
        [(1.0, f"Study number {i}", 2020, entries[i]["author_match"]) for i in range(6)]
    assert all(e["author_match"] is not None for e in entries)


def test_validate_bib_keyless_stops_at_the_first_429_and_leaves_the_rest_unchecked(monkeypatch):
    _fast(monkeypatch)
    # first two answered, the third throttled: S2 is not asked again in this request
    entries, calls = _validate(monkeypatch, lambda n: 200 if n <= 2 else 429)
    assert len(calls) == 3
    conf = [e["s2_confidence"] for e in entries]
    assert conf[:2] == [1.0, 1.0]
    assert conf[2:] == [None] * 4                   # unchecked, never 0.0 ("not found")


def test_validate_bib_keyless_gate_is_per_request(monkeypatch):
    _fast(monkeypatch)
    _validate(monkeypatch, lambda n: 429)
    entries, calls = _validate(monkeypatch, lambda n: 200)
    assert len(calls) == 6 and all(e["s2_confidence"] == 1.0 for e in entries)
