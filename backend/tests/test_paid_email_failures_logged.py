"""A customer email that does not go out now leaves a log line at the right level, and a hostile
Retry-After cannot hold a paid job. What is sent and what callers receive is unchanged."""
import logging

import pytest

from latextools import delivery, lab


class _Resp:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = ""

    def json(self):
        return {"id": "email_1"}


class _Client:
    def __init__(self, seq):
        self.seq = list(seq)

    async def post(self, *a, **k):
        return self.seq.pop(0)


@pytest.mark.asyncio
async def test_missing_api_key_is_an_error(monkeypatch, caplog):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    with caplog.at_level(logging.ERROR, logger=delivery.logger.name):
        out = await delivery.send_email(None, to="a@example.com", subject="Your review", html="x")
    assert out == {"status": "skipped", "reason": "no_api_key"}
    assert "RESEND_API_KEY not set; email not sent" in caplog.text
    assert "a@example.com" not in caplog.text


@pytest.mark.asyncio
async def test_invalid_address_is_logged(monkeypatch, caplog):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    with caplog.at_level(logging.WARNING, logger=delivery.logger.name):
        out = await delivery.send_email(None, to="not-an-address", subject="s", html="x")
    assert out == {"status": "error", "reason": "invalid_email"}
    assert "address rejected as invalid (not..." in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("header,expected", [("3600", 30.0), ("-5", 0.0), ("4", 4.0)])
async def test_retry_after_is_bounded(monkeypatch, header, expected):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    slept = []

    async def _sleep(d):
        slept.append(d)

    monkeypatch.setattr("asyncio.sleep", _sleep)
    out = await delivery.send_email(_Client([_Resp(429, {"retry-after": header}), _Resp(200)]),
                                    to="a@example.com", subject="s", html="x")
    assert out == {"status": "ok", "id": "email_1"}
    assert slept == [expected]


class _Store:
    def __init__(self):
        self.plans = {}


@pytest.mark.asyncio
async def test_lab_grant_email_failure_is_logged(caplog):
    plan = {"plan_id": "lab_x", "email": "a@example.com", "product": "", "root": "g1", "period_end": 0, "nonce": "n1"}
    res = {"plan": plan, "minted": [{"key": "g1", "tokens": ["t1"], "grant": {"ends": 0}}]}

    async def _fail(**kw):
        return {"status": "error", "reason": "resend_http_500"}

    with caplog.at_level(logging.ERROR, logger=lab.logger.name):
        out = await lab.notify(_Store(), res, send_email=_fail, secret="s" * 32, now=0)
    assert out["errors"] == 1 and out.get("grants", 0) == 0
    assert "lab: grant email not sent for plan lab_x" in caplog.text
