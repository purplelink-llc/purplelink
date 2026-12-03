"""/validate-bib S2 check by DOI batch (2026-12-02). Keyed title searches 1.1 s apart drew 49-55 S2 429s on 50 entries
and answered 26-31 in 88 s; one POST /paper/batch answered 44 of 45 DOIs in 0.3 s. Entries with a DOI are now looked up
in one batch call; a batch record settles the entry only when its title matches the cited title, and every other
entry (no DOI, no record, weak match, failed batch) gets the per-entry title search exactly as before. A record that
is the same paper the search found gives the same entry output."""
import asyncio
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import papercheck as pc

_real_sleep = asyncio.sleep


async def _no_sleep(delay, *a, **k):
    await _real_sleep(0)


def _bib(entries):
    out = []
    for i, (title, doi) in enumerate(entries):
        d = f"  doi = {{{doi}}},\n" if doi else ""
        out.append(f"@article{{k{i},\n  author = {{Smith, Ann}},\n  title = {{{title}}},\n  journal = {{J}},\n"
                   f"  year = {{2020}},\n{d}}}")
    return "\n\n".join(out)


def _rec(title, year=2020, authors=("Ann Smith",)):
    return {"paperId": "p", "title": title, "year": year, "venue": "J", "authors": [{"name": a} for a in authors]}


def _run(monkeypatch, bib, *, batch=None, search=None, key="K"):
    """batch(ids) -> (status, body); search(query) -> (status, body). Returns (entries, calls)."""
    import app as backend_app

    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    monkeypatch.setattr(backend_app, "rate_dict", {})
    if key:
        monkeypatch.setenv("S2_API_KEY", key)
    else:
        monkeypatch.delenv("S2_API_KEY", raising=False)
    calls = {"batch": [], "search": [], "batch_headers": []}
    orig_get, orig_post = httpx.AsyncClient.get, httpx.AsyncClient.post

    async def _get(self, url, **kw):
        if httpx.URL(str(url)).host != "api.semanticscholar.org":
            return await orig_get(self, url, **kw)
        q = kw["params"]["query"]
        calls["search"].append(q)
        status, body = search(q) if search else (200, {"data": [_rec(q)]})
        return httpx.Response(status, json=body, request=httpx.Request("GET", url))

    async def _post(self, url, **kw):
        if httpx.URL(str(url)).host != "api.semanticscholar.org":
            return await orig_post(self, url, **kw)
        ids = kw["json"]["ids"]
        calls["batch"].append(ids)
        calls["batch_headers"].append(kw.get("headers") or {})
        status, body = batch(ids) if batch else (500, {})
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", _get)
    monkeypatch.setattr(httpx.AsyncClient, "post", _post)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=backend_app.web.local()), base_url="http://t") as c:
            return await c.post("/validate-bib", files={"file": ("r.bib", bib.encode(), "text/plain")},
                                data={"check_s2": "true", "check_crossref": "false"})
    r = asyncio.run(go())
    assert r.status_code == 200
    return r.json()["entries"], calls


ENTRIES = [("Study of trust in online markets", "10.1/a"), ("Phishing detection with transformers", "10.1/b"),
           ("A paper without any doi", None)]


def test_doi_entries_take_one_batch_call_and_only_the_rest_are_searched(monkeypatch):
    titles = {"DOI:10.1/a": ENTRIES[0][0], "DOI:10.1/b": ENTRIES[1][0]}
    entries, calls = _run(monkeypatch, _bib(ENTRIES), batch=lambda ids: (200, [_rec(titles[i]) for i in ids]))
    assert calls["batch"] == [["DOI:10.1/a", "DOI:10.1/b"]]
    assert calls["batch_headers"][0].get("x-api-key") == "K"
    assert calls["search"] == ["A paper without any doi"]
    assert [e["s2_confidence"] for e in entries] == [1.0, 1.0, 1.0]


def _fields(e):
    return {k: e[k] for k in ("s2_confidence", "s2_title", "s2_year", "s2_authors", "author_match")}


def test_same_paper_gives_the_same_entry_output_as_the_search(monkeypatch):
    # recorded shape: search hit and batch record describe the same paper
    hit = _rec("Study of Trust in Online Markets", year=2019, authors=("Ann Smith", "Bo Li"))
    bib = _bib([ENTRIES[0]])
    by_search, _ = _run(monkeypatch, bib, batch=lambda ids: (429, {}), search=lambda q: (200, {"data": [hit]}))
    by_batch, calls = _run(monkeypatch, bib, batch=lambda ids: (200, [hit]), search=lambda q: (200, {"data": []}))
    assert calls["search"] == []
    assert _fields(by_batch[0]) == _fields(by_search[0])
    assert by_batch[0] == by_search[0]


def test_failed_batch_falls_back_to_searching_every_entry(monkeypatch):
    entries, calls = _run(monkeypatch, _bib(ENTRIES), batch=lambda ids: (429, {}))
    assert len(calls["batch"]) == 1 + pc.S2_BATCH_RETRIES
    assert sorted(calls["search"]) == sorted(t for t, _ in ENTRIES)
    assert all(e["s2_confidence"] == 1.0 for e in entries)


def test_missing_record_or_weak_title_match_is_searched(monkeypatch):
    def batch(ids):
        return 200, [None, _rec("Something else entirely about cooking")]
    entries, calls = _run(monkeypatch, _bib(ENTRIES), batch=batch)
    assert sorted(calls["search"]) == sorted(t for t, _ in ENTRIES)
    assert [e["s2_title"] for e in entries] == [t for t, _ in ENTRIES]   # the search result, not the wrong record


def test_wrong_length_batch_answer_is_ignored(monkeypatch):
    entries, calls = _run(monkeypatch, _bib(ENTRIES), batch=lambda ids: (200, [_rec(ENTRIES[0][0])]))
    assert sorted(calls["search"]) == sorted(t for t, _ in ENTRIES)


def test_keyless_batch_sends_no_key_and_settles_entries(monkeypatch):
    titles = {"DOI:10.1/a": ENTRIES[0][0], "DOI:10.1/b": ENTRIES[1][0]}
    entries, calls = _run(monkeypatch, _bib(ENTRIES), key="",
                          batch=lambda ids: (200, [_rec(titles[i]) for i in ids]))
    assert "x-api-key" not in calls["batch_headers"][0]
    assert calls["search"] == ["A paper without any doi"]


def test_batch_post_shares_the_keyed_pacer(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    state = {"now": 0, "peak": 0}

    class _Client:
        async def _hit(self):
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
            await _real_sleep(0.005)
            state["now"] -= 1
            return httpx.Response(200, json=[])

        async def get(self, url, **kw):
            return await self._hit()

        async def post(self, url, **kw):
            assert kw["json"] == {"ids": ["DOI:10.1/a"]} and kw["headers"] == {"x-api-key": "K"}
            return await self._hit()

    async def go():
        c = _Client()
        await asyncio.gather(pc.s2_batch_post(c, ["DOI:10.1/a"], fields="title", key="K"),
                             pc.s2_keyed_get(c, "https://api.semanticscholar.org/x", key="K"),
                             pc.s2_batch_post(c, ["DOI:10.1/a"], fields="title", key="K"))
    asyncio.run(go())
    assert state["peak"] == 1
