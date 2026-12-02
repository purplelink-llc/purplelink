"""Citation audit abstract fetches are paced and retried (2026-12-02). Fetching every abstract at once drew 22-25
OpenAlex 429s and 9 CrossRef 429s on a 40-claim audit, and 19-20 claims came back "Source unavailable" against 15
when the same references were fetched one at a time."""
import asyncio
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import citation_audit as ca
from latextools import papercheck as pc
from latextools.papercheck import PaperReference, PaperStructure


class _Resp:
    def __init__(self, code, payload=None, headers=None):
        self.status_code = code
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload


class _Client:
    """OpenAlex answers 429 for the first `throttle` calls, then the abstract. Everything else is a 404."""

    def __init__(self, throttle=0, retry_after="0"):
        self.throttle = throttle
        self.retry_after = retry_after
        self.calls = {"openalex": 0, "other": 0}
        self.in_flight = 0
        self.peak = 0

    async def get(self, url, **kwargs):
        if "openalex.org" not in url:
            self.calls["other"] += 1
            return _Resp(404)
        self.calls["openalex"] += 1
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        await asyncio.sleep(0.01)
        self.in_flight -= 1
        if self.throttle > 0:
            self.throttle -= 1
            return _Resp(429, headers={"retry-after": self.retry_after})
        return _Resp(200, {"abstract_inverted_index": {"Deep": [0], "nets": [1]}, "title": "Deep nets"})


def _fast(monkeypatch):
    monkeypatch.setattr(ca, "OPENALEX_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(ca, "S2_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(pc, "CROSSREF_MIN_INTERVAL", 0.0)


def test_openalex_429_is_retried_not_reported_unavailable(monkeypatch):
    _fast(monkeypatch)
    client = _Client(throttle=2)
    ref = PaperReference(raw="x", title="Deep nets", doi="10.1/x")
    out = asyncio.run(ca.fetch_source_abstract(client, "1", ref))
    assert (out.status, out.source, out.text) == ("ok", "openalex", "Deep nets")
    assert client.calls["openalex"] == 3 and client.calls["other"] == 0


def test_spent_daily_budget_is_not_waited_out(monkeypatch):
    # OpenAlex answers a spent daily budget with a Retry-After of hours: fall through to the next source at once.
    _fast(monkeypatch)
    client = _Client(throttle=99, retry_after="6849")
    ref = PaperReference(raw="x", title="Deep nets", doi="10.1/x")
    out = asyncio.run(ca.fetch_source_abstract(client, "1", ref))
    assert out.status == "unavailable"
    assert client.calls["openalex"] == 1


def test_openalex_burst_is_bounded(monkeypatch):
    _fast(monkeypatch)
    client = _Client()
    refs = [PaperReference(raw=f"r{i}", title=f"t{i}", doi=f"10.1/{i}") for i in range(12)]

    async def burst():
        return await asyncio.gather(*[ca.fetch_source_abstract(client, str(i), r) for i, r in enumerate(refs)])

    got = asyncio.run(burst())
    assert all(g.status == "ok" for g in got)
    assert client.peak <= ca.OPENALEX_MAX_IN_FLIGHT


def test_each_reference_is_fetched_once_per_audit(monkeypatch):
    refs = [PaperReference(raw="[1] Smith 2021 Deep nets", title="Deep nets", doi="10.1/x")]
    body = "Our method outperforms baselines [1]. The gains are large [1]. Prior work agrees [1]."
    struct = PaperStructure(body=body, references=refs)
    calls = []

    async def _fake_fetch(client, ref_key, ref):
        calls.append(ref_key)
        return ca.SourceAbstract(ref_key=ref_key, text="We show big gains.", status="ok", source="openalex")

    async def _fake_assess(client, pairs):
        return [ca.AuditFinding(c.claim_sentence, s.ref_key, "Supported") for c, s in pairs]

    monkeypatch.setattr(ca, "fetch_source_abstract", _fake_fetch)
    monkeypatch.setattr(ca, "assess_claims", _fake_assess)
    audit = asyncio.run(ca.run_citation_audit(object(), struct))
    assert audit["audited"] == 3
    assert calls == ["1"]
    assert all(f["ref_key"] == "1" for f in audit["findings"])
