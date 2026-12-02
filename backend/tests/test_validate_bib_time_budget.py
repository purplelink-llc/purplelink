"""/validate-bib answers inside the web function's 150 s limit (2026-12-02). Paced CrossRef checks take about 70 s
for 100 entries live; past VALIDATE_BIB_NETWORK_BUDGET_SECONDS the unfinished checks are cancelled and their
entries come back unchecked instead of the whole request timing out."""
import asyncio
import io
import sys
import time
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

BIB = "\n\n".join(
    f"@article{{k{i},\n  author = {{Smith, Ann}},\n  title = {{A study of thing number {i}}},\n"
    f"  journal = {{J}},\n  year = {{2020}},\n}}" for i in range(3)
)


def test_slow_checks_are_cut_at_the_budget(monkeypatch):
    from fastapi.testclient import TestClient

    import app as backend_app
    from latextools import papercheck as pc

    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setattr(backend_app, "VALIDATE_BIB_NETWORK_BUDGET_SECONDS", 0.5)
    monkeypatch.setattr(pc, "CROSSREF_SEARCH_MIN_INTERVAL", 0.0)

    async def _fake_get(self, url, **kwargs):
        title = kwargs["params"]["query.bibliographic"]
        if title.endswith("2"):
            await asyncio.sleep(5)        # one entry's lookup hangs
        return httpx.Response(200, json={"message": {"items": [{"title": [title], "DOI": "10.1/x"}]}},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    client = TestClient(backend_app.web.local())
    started = time.monotonic()
    resp = client.post(
        "/validate-bib",
        files={"file": ("refs.bib", io.BytesIO(BIB.encode()), "text/plain")},
        data={"check_crossref": "true"},
    )
    assert time.monotonic() - started < 3
    assert resp.status_code == 200
    conf = [e["crossref_confidence"] for e in resp.json()["entries"]]
    assert conf == [1.0, 1.0, None]
