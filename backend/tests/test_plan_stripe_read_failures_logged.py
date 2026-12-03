"""The daily lab and annual sweeps skip a plan whose Stripe subscription cannot be read (no blind send).
That stays; what is new is a log line saying which plan was skipped and why. Return values are unchanged."""
import logging
from types import SimpleNamespace

import pytest

from latextools import annual, lab


async def _raise(_sub):
    raise RuntimeError("stripe down")


async def _never(**kw):
    raise AssertionError("no email may be sent for a plan that could not be read")


@pytest.mark.asyncio
async def test_lab_sweep_logs_a_read_that_raised(caplog):
    store = SimpleNamespace(plans={"lab_1": {"plan_id": "lab_1", "subscription_id": "sub_1"}})
    with caplog.at_level(logging.ERROR, logger=lab.logger.name):
        out = await lab.run_sweep(store, now=0, secret="s", gen_token=None,
                                  fetch_subscription=_raise, send_email=_never)
    assert out["errors"] == 1 and out["plans"] == 1
    assert "lab sweep: subscription read raised for plan lab_1" in caplog.text


@pytest.mark.asyncio
async def test_annual_sweep_logs_a_read_that_raised(caplog):
    store = SimpleNamespace(plans={"pl_1": {"plan_id": "pl_1", "subscription_id": "sub_1"}})

    async def _no_renew(_res):
        raise AssertionError

    with caplog.at_level(logging.ERROR, logger=annual.logger.name):
        out = await annual.run_sweep(store, now=0, secret="s", cfg={}, gen_token=None, canonical_email=str,
                                     fetch_subscription=_raise, send_email=_never, on_renewed=_no_renew)
    assert out["errors"] == 1
    assert "annual sweep: subscription read raised for plan pl_1" in caplog.text


@pytest.fixture
def backend_app():
    import app as backend_app
    return backend_app


@pytest.mark.asyncio
@pytest.mark.parametrize("fn,kind", [("_lab_fetch_subscription", "lab"), ("_annual_fetch_subscription", "annual")])
async def test_fetch_logs_a_stripe_error_status(backend_app, monkeypatch, caplog, fn, kind):
    monkeypatch.setattr(backend_app._stripe_account, "lookup_keys", lambda: ["sk_test_x"])

    async def _fetch_any(client, method, url, **kw):
        return SimpleNamespace(status_code=503), "sk_test_x"

    monkeypatch.setattr(backend_app._stripe_account, "fetch_any", _fetch_any)
    with caplog.at_level(logging.WARNING, logger=backend_app.logger.name):
        assert await getattr(backend_app, fn)("sub_ABC") is None
    assert f"{kind}: Stripe answered 503 for subscription sub_ABC" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("fn,kind", [("_lab_fetch_subscription", "lab"), ("_annual_fetch_subscription", "annual")])
async def test_fetch_logs_a_missing_stripe_key(backend_app, monkeypatch, caplog, fn, kind):
    monkeypatch.setattr(backend_app._stripe_account, "lookup_keys", lambda: [])
    with caplog.at_level(logging.ERROR, logger=backend_app.logger.name):
        assert await getattr(backend_app, fn)("sub_ABC") is None
    assert f"{kind}: no Stripe key configured" in caplog.text
