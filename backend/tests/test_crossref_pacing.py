"""crossref_get: the one path to api.crossref.org (2026-12-02). CrossRef answers 429 above 3 searches or 10 lookups
per second; the free check lost references to it and the paid layer-2 gather lost 27 of 30 title searches."""
import asyncio

from latextools import papercheck as pc


class _Resp:
    def __init__(self, code, headers=None):
        self.status_code = code
        self.headers = headers or {}


class _Client:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = 0
        self.in_flight = 0
        self.peak = 0
        self.starts = []

    async def get(self, url, **kwargs):
        self.calls += 1
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        self.starts.append(asyncio.get_running_loop().time())
        await asyncio.sleep(0.01)
        self.in_flight -= 1
        return _Resp(self.codes.pop(0) if self.codes else 200, {"retry-after": "0"})


def test_retries_429_then_returns_success():
    client = _Client([429, 429, 200])
    resp = asyncio.run(pc.crossref_get(client, "https://api.crossref.org/works/10.1/x"))
    assert resp.status_code == 200 and client.calls == 3


def test_gives_up_after_the_retry_budget():
    client = _Client([429] * 10)
    resp = asyncio.run(pc.crossref_get(client, "https://api.crossref.org/works/10.1/x"))
    assert resp.status_code == 429 and client.calls == pc.CROSSREF_RETRIES + 1


def test_does_not_retry_other_statuses():
    client = _Client([404])
    resp = asyncio.run(pc.crossref_get(client, "https://api.crossref.org/works/10.1/x"))
    assert resp.status_code == 404 and client.calls == 1


def test_searches_are_paced_and_bounded():
    client = _Client([])

    async def burst():
        await asyncio.gather(*[pc.crossref_get(client, "https://api.crossref.org/works", params={"q": i})
                               for i in range(6)])

    asyncio.run(burst())
    assert client.peak <= pc.CROSSREF_MAX_IN_FLIGHT
    gaps = [b - a for a, b in zip(client.starts, client.starts[1:])]
    assert min(gaps) >= pc.CROSSREF_SEARCH_MIN_INTERVAL - 0.02
