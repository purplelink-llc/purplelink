"""check_references under CrossRef throttling (2026-12-02). One unpaced gather drew 25-27 429s on a 50-entry list;
a failed title search returned [] so a throttled entry read as not_found, and one 429 latched crossref_down so every
later entry skipped CrossRef search. Now CrossRef goes through papercheck.crossref_get (paced, retried), a failed
search reads as a failed lookup, and only a hard failure (no answer, 5xx) latches."""
import asyncio
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import citation_check as cc
from latextools import papercheck as pc

TEXT = "\n".join(
    f"Smith, A. ({2010 + i}). A careful study of widget number {i} in large systems. Journal of Widgets, {i}, 1-10."
    for i in range(4)
)


def _fast(monkeypatch):
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)


def _run(handler):
    refs, _ = cc.parse_references(TEXT)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await cc.check_references(c, refs)
    return asyncio.run(go())


def _item(q):
    i = int(q.split("widget number ")[1].split(" ")[0])
    return {"title": [f"A careful study of widget number {i} in large systems"], "DOI": f"10.1/w{i}",
            "issued": {"date-parts": [[2010 + i]]}, "author": [{"given": "A", "family": "Smith"}],
            "container-title": ["Journal of Widgets"]}


def test_throttled_everywhere_is_lookup_failed_not_not_found(monkeypatch):
    _fast(monkeypatch)

    def handler(request):
        return httpx.Response(429, headers={"retry-after": "0"})
    out = _run(handler)
    assert [r["status"] for r in out] == ["lookup_failed"] * 4


def test_one_throttled_search_is_retried_and_does_not_skip_later_entries(monkeypatch):
    _fast(monkeypatch)
    state = {"searches": 0, "in_flight": 0, "peak": 0}

    async def handler(request):
        assert request.url.host == "api.crossref.org"
        state["in_flight"] += 1
        state["peak"] = max(state["peak"], state["in_flight"])
        await asyncio.sleep(0.01)
        state["in_flight"] -= 1
        state["searches"] += 1
        if state["searches"] == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        q = request.url.params["query.bibliographic"]
        return httpx.Response(200, json={"message": {"items": [_item(q)]}})

    out = _run(handler)
    assert [r["status"] for r in out] == ["found"] * 4
    assert state["searches"] == 5          # four searches plus the one retry
    assert state["peak"] <= pc.CROSSREF_MAX_IN_FLIGHT


def test_check_retractions_shares_one_budget_across_its_two_stages(monkeypatch):
    # The Modal function stops at 60 s; with DEADLINE_SECONDS at 40, two full stages back to back would pass it.
    from mcp.shared import memory as mcp_memory

    from latextools import citation_server as cs

    assert cc.DEADLINE_SECONDS + cc.DEADLINE_SECONDS > 60 > cc.DEADLINE_SECONDS
    seen = {}

    async def slow_dois(client, dois, deadline=cc.DEADLINE_SECONDS):
        await asyncio.sleep(0.3)
        return [{"doi": d, "status": "none", "title": None, "notices": [], "note": ""} for d in dois]

    async def refs(client, refs, deadline=cc.DEADLINE_SECONDS):
        seen["deadline"] = deadline
        return [cc._result(r, "found", None, [], []) for r in refs]

    monkeypatch.setattr(cc, "retractions_for_dois", slow_dois)
    monkeypatch.setattr(cc, "check_references", refs)
    monkeypatch.setattr(cc, "DEADLINE_SECONDS", 6.0)
    monkeypatch.setattr(cs, "_client_factory", lambda: httpx.AsyncClient())
    monkeypatch.setattr(cs, "_rate_check", lambda ip: True)
    server = cs.build_server()
    text = "doi:10.1038/nature14539\nSmith, A. (2020). A careful study of widget number 1 in large systems. J, 1, 2."

    async def go():
        async with mcp_memory.create_connected_server_and_client_session(server._mcp_server) as s:
            return await s.call_tool("check_retractions", {"references": text})

    asyncio.run(go())
    assert 5.0 <= seen["deadline"] <= 6.0 - 0.3 + 0.05
