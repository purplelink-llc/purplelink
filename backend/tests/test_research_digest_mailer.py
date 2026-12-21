# backend/tests/test_research_digest_mailer.py
import sys
from pathlib import Path
BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from research_digest.harvester import Paper
from research_digest.models import DigestItem, WeeklyDigest
from research_digest.mailer import (
    subscriber_email_html,
    notify_subscribers,
    subscriber_email_text,
    LIST_BROADCAST_URL,
)


def _digest():
    paper = Paper(
        title="Resistance training preserves lean mass during GLP-1 therapy",
        authors=["A. Researcher"],
        source="PubMed",
        is_preprint=False,
        venue="Journal of Clinical Endocrinology",
        pub_date="2026-09-10",
        url="https://pubmed.ncbi.nlm.nih.gov/example",
        abstract="An abstract.",
    )
    item = DigestItem(
        paper=paper,
        relevance=3,
        summary="A two-sentence plain-language summary of the finding.",
        why_it_matters="This matters because it is directly on-topic for readers.",
    )
    return WeeklyDigest(
        date="2026-09-14",
        week_label="September 14-20, 2026",
        slug="2026-09-14",
        intro="This week's roundup covers one notable paper.",
        items=[item],
    )


def test_subscriber_email_html_renders_every_item():
    html = subscriber_email_html(_digest())
    assert "Resistance training preserves lean mass during GLP-1 therapy" in html
    assert "Journal of Clinical Endocrinology" in html
    assert "A two-sentence plain-language summary" in html
    assert "This matters because" in html
    assert "September 14-20, 2026" in html


def test_subscriber_email_html_escapes_content():
    digest = _digest()
    digest.items[0].summary = "A <script>alert(1)</script> summary."
    html = subscriber_email_html(digest)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


class _FakeResp:
    def __init__(self, status_code=201, text="{}"):
        self.status_code = status_code
        self.text = text


class _FakeClient:
    def __init__(self, status_code=201):
        self.status_code = status_code
        self.calls = []

    async def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        return _FakeResp(status_code=self.status_code)


def test_notify_subscribers_skips_without_secret():
    client = _FakeClient()
    ok = asyncio.run(notify_subscribers(client, _digest(), ""))
    assert ok is False
    assert client.calls == []


def test_notify_subscribers_queues_on_site_list_24h_out():
    client = _FakeClient(status_code=200)
    ok = asyncio.run(notify_subscribers(client, _digest(), "fake-secret"))
    assert ok is True
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["url"] == LIST_BROADCAST_URL == "https://liftwhileyoulose.com/.netlify/functions/list-broadcast"
    assert call["headers"]["Authorization"] == "Bearer fake-secret"
    body = call["json"]
    assert body["action"] == "queue"
    assert body["id"] == "roundup-2026-09-14"
    assert "September 14-20, 2026" in body["subject"]
    # Regression guard: the review buffer the design depends on. If this became 0,
    # subscribers would get the email before Ben's review copy lands.
    assert body["delayHours"] == 24
    assert "Resistance training preserves lean mass" in body["text"]
    assert "Resistance training preserves lean mass" in body["html"]
    for part in (body["html"], body["text"], body["subject"]):
        assert "\u2014" not in part
        assert "MuscleOnGLP" not in part


def test_subscriber_email_text_lists_every_item():
    text = subscriber_email_text(_digest())
    assert "1. Resistance training preserves lean mass during GLP-1 therapy (Journal of Clinical Endocrinology)" in text
    assert "https://pubmed.ncbi.nlm.nih.gov/example" in text


def test_notify_subscribers_returns_false_on_http_error():
    client = _FakeClient(status_code=409)
    ok = asyncio.run(notify_subscribers(client, _digest(), "fake-secret"))
    assert ok is False


def test_notify_subscribers_never_raises_on_transport_error():
    class _RaisingClient:
        async def post(self, *a, **k):
            raise ConnectionError("boom")

    ok = asyncio.run(notify_subscribers(_RaisingClient(), _digest(), "fake-secret"))
    assert ok is False
