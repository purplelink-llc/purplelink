"""papercheck.paced_get retries a 500/502/504 once; 429/503 keep their full retry count; other codes none.

Live probe 2026-12-02: a single CrossRef 500 left one reference of an ICML paper unchecked in the free preview.
"""
import asyncio

import pytest

from latextools import papercheck as pc


class _Resp:
    def __init__(self, code):
        self.status_code = code
        self.headers = {}


class _Client:
    def __init__(self, codes):
        self.codes = list(codes)
        self.calls = 0

    async def get(self, url, **kw):
        self.calls += 1
        return _Resp(self.codes.pop(0) if self.codes else 200)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    real = asyncio.sleep

    async def fast(_s, *a, **k):
        await real(0)
    monkeypatch.setattr(pc.asyncio, "sleep", fast)


def _get(codes, pool):
    client = _Client(codes)

    async def go():
        return await pc.paced_get(client, "https://api.crossref.org/works/10.1/x", pool=pool, interval=0.0,
                                  max_in_flight=1)
    resp = asyncio.run(go())
    return resp.status_code, client.calls


@pytest.mark.parametrize("code", [500, 502, 504])
def test_one_5xx_is_retried(code):
    assert _get([code], f"t-{code}-a") == (200, 2)


@pytest.mark.parametrize("code", [500, 502, 504])
def test_a_repeated_5xx_is_returned_after_one_retry(code):
    assert _get([code, code, code], f"t-{code}-b") == (code, 2)


def test_429_keeps_its_full_retries():
    assert _get([429, 429, 429], "t-429") == (200, 4)
    assert _get([429] * 5, "t-429-b") == (429, pc.CROSSREF_RETRIES + 1)


@pytest.mark.parametrize("code", [400, 404, 501])
def test_other_codes_are_not_retried(code):
    assert _get([code], f"t-{code}") == (code, 1)
