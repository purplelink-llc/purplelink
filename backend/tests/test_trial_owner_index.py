"""/lifecycle/trial asks "does this address own ModernTex" by key (an owner marker) and no longer reads every lifecycle
entry. Markers are written by /lifecycle/register, kept true by the daily sweep, and hidden from the dashboard counts.
Until the sweep has built them once (the ready flag), the route still scans, so nothing changes on the day this ships."""
import time

import pytest
from fastapi.testclient import TestClient

import app as backend_app


class _CountingDict:
    """A dict that records full reads (items) so a test can prove the route did not do one."""

    def __init__(self):
        self._d = {}
        self.item_reads = 0

    def get(self, k, default=None):
        return self._d.get(k, default)

    def __setitem__(self, k, v):
        self._d[k] = v

    def __delitem__(self, k):
        del self._d[k]

    def items(self):
        self.item_reads += 1
        return list(self._d.items())

    def keys(self):
        return list(self._d)

    def backfill(self):
        return 0

    def __len__(self):
        return len(self._d)


@pytest.fixture()
def env(monkeypatch):
    import modal
    from latextools import delivery
    from latextools.durable_dict import DurableDict

    # The sweep reads other stores too (tokens, referrals, plans). Replace every Modal-backed store, as CI has no Modal
    # credentials and a test must never read a real one.
    for name, value in list(vars(backend_app).items()):
        if isinstance(value, (DurableDict, modal.Dict)):
            monkeypatch.setattr(backend_app, name, _CountingDict())
    lifecycle, optout = _CountingDict(), _CountingDict()
    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setattr(backend_app, "customer_lifecycle_dict", lifecycle)
    monkeypatch.setattr(backend_app, "lifecycle_optout_dict", optout)
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    sent = []

    async def fake_send(client, **kw):
        sent.append(kw)
        return {"status": "ok"}

    monkeypatch.setattr(delivery, "send_email", fake_send)
    return TestClient(backend_app.web.local()), lifecycle, optout, sent


def _register(http, session_id, email):
    return http.post("/lifecycle/register", json={"session_id": session_id, "email": email, "product": "moderntex"},
                     headers={"x-webhook-secret": "s"})


def test_register_writes_an_owner_marker(env):
    http, lifecycle, _o, _s = env
    assert _register(http, "cs_1", "Owner@Example.com").json() == {"status": "registered"}
    marker = lifecycle.get("owner:moderntex:owner@example.com")
    assert marker["product"] == "moderntex-owner" and marker["email"] == "owner@example.com"
    # A repeat registration (Stripe retry) leaves one marker and does not re-register the entry.
    assert _register(http, "cs_1", "owner@example.com").json() == {"status": "exists"}


def test_trial_signup_with_markers_never_reads_every_entry(env):
    http, lifecycle, _o, sent = env
    for i in range(50):
        lifecycle[f"cs_other{i}"] = {"email": f"x{i}@example.com", "product": "paper-review", "purchased_at": 1}
    _register(http, "cs_1", "owner@example.com")
    backend_app._reconcile_owner_markers(lifecycle, lifecycle.items(), backend_app.lifecycle_optout_dict, time.time())
    reads_before = lifecycle.item_reads

    assert http.post("/lifecycle/trial", json={"email": "OWNER@example.com"}).json() == {"status": "ok"}
    assert lifecycle.get("trial:owner@example.com") is None and sent == []   # an owner gets no trial emails

    assert http.post("/lifecycle/trial", json={"email": "new@example.com"}).json() == {"status": "ok"}
    assert lifecycle.get("trial:new@example.com")["product"] == "moderntex-trial" and len(sent) == 1
    assert lifecycle.item_reads == reads_before, "the trial route read every lifecycle entry"


def test_before_the_sweep_has_run_the_route_still_finds_existing_owners(env):
    http, lifecycle, _o, sent = env
    lifecycle["cs_old"] = {"email": "old@example.com", "product": "moderntex", "purchased_at": 1}   # no marker, no flag
    assert http.post("/lifecycle/trial", json={"email": "old@example.com"}).json() == {"status": "ok"}
    assert sent == [] and lifecycle.get("trial:old@example.com") is None


def test_reconcile_adds_missing_markers_removes_stale_and_sets_ready(env):
    _h, lifecycle, optout, _s = env
    now = time.time()
    lifecycle["cs_a"] = {"email": "a@example.com", "product": "moderntex", "purchased_at": now - 86400, "last_stage_sent": None}
    lifecycle["cs_done"] = {"email": "done@example.com", "product": "moderntex", "purchased_at": 1,
                            "last_stage_sent": backend_app.LIFECYCLE_STAGES_BY_PRODUCT["moderntex"][-1][0],
                            "last_sent_at": now - 40 * 86400}
    lifecycle["cs_out"] = {"email": "out@example.com", "product": "moderntex", "purchased_at": now}
    optout["out@example.com"] = True
    lifecycle["cs_rev"] = {"email": "rev@example.com", "product": "paper-review", "purchased_at": now}
    lifecycle["owner:moderntex:done@example.com"] = backend_app._owner_marker("done@example.com", now)
    lifecycle["owner:moderntex:ghost@example.com"] = backend_app._owner_marker("ghost@example.com", now)

    out = backend_app._reconcile_owner_markers(lifecycle, lifecycle.items(), optout, now)

    assert out == {"added": 1, "removed": 2}
    assert lifecycle.get("owner:moderntex:a@example.com")
    for gone in ("done", "ghost", "out", "rev"):
        assert lifecycle.get(f"owner:moderntex:{gone}@example.com") is None, gone
    assert lifecycle.get("owner-index:ready")
    assert backend_app._reconcile_owner_markers(lifecycle, lifecycle.items(), optout, now) == {"added": 0, "removed": 0}


def test_the_daily_sweep_builds_the_markers_and_sends_nothing_for_them(env):
    _h, lifecycle, _o, sent = env
    now = time.time()
    lifecycle["cs_a"] = {"email": "a@example.com", "product": "moderntex", "purchased_at": now - 60,
                         "last_stage_sent": None}
    backend_app.lifecycle_email_sweep.local()
    assert lifecycle.get("owner:moderntex:a@example.com")["product"] == "moderntex-owner"
    assert lifecycle.get("owner-index:ready")
    assert sent == []                        # nothing is due yet, and the markers themselves never email
    backend_app.lifecycle_email_sweep.local()
    assert sent == []


def test_markers_and_flag_are_ignored_by_the_sweep_and_the_dashboard(env):
    _h, lifecycle, optout, _s = env
    now = time.time()
    lifecycle["cs_a"] = {"email": "a@example.com", "product": "moderntex", "purchased_at": now}
    backend_app._reconcile_owner_markers(lifecycle, lifecycle.items(), optout, now)
    entries = lifecycle.items()
    summary = backend_app.lifecycle_summary(entries)
    assert summary["entries_by_product"] == {"moderntex": 1}
    marker = lifecycle.get("owner:moderntex:a@example.com")
    assert backend_app._lifecycle_next_stage(marker, now + 365 * 86400) is None
    assert not backend_app._lifecycle_entry_finished(marker, now + 365 * 86400)
    # A marker is not a purchase: it must not make the buyer's own session look like it was followed by another.
    assert backend_app._sessions_with_later_purchase(entries) == set()
