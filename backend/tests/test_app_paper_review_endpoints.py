"""HTTP-level coverage for the /paper-review/* token + billing endpoints
in backend/app.py: register-token, redeem-session, submit, and status.

backend/app.py's routes are closures inside a `@modal.asgi_app()` function
(`web()`), and the module wires several `modal.Dict.from_name(...)` stores
at import time. Those Dicts are lazily hydrated: constructing them is free,
but the first `.get`/`.put`/`[]` on one makes a real network call to
Modal's control plane against whatever credentials are active in
`~/.modal.toml` (including on a dev machine that has a *live* Modal
account, i.e. the same named Dicts used in production). We must not let
tests touch that.

Instead: `modal.Function.local()` runs the decorated function body directly
in-process without deploying/needing Modal auth, so `app.web.local()` hands
back the real FastAPI app with all the real route logic. We monkeypatch the
four module-level `modal.Dict`/`modal.Function` handles the routes close
over (`paper_tokens_dict`, `paper_jobs_dict`, `paper_token_claims_dict`,
`rate_dict`, plus the `.spawn()` entry points on the pipeline functions)
with hermetic in-memory fakes before building the app, so every request
exercises the actual endpoint code with zero network calls.

This covers exactly the security/billing-relevant paths called out as
untested: token expiry, wrong-product rejection, already_used / double
redemption, and malformed request bodies.
"""

import io
import time

import pytest
from fastapi.testclient import TestClient


class _AioBridge:
    """Wraps a sync callable so `<callable>.aio(...)` awaits it, mirroring
    the real Modal client shape where `.get`/`.put`/`.pop`/`.spawn` each
    carry an `.aio` attribute for the async variant."""

    def __init__(self, fn):
        self._fn = fn

    def __call__(self, *args, **kwargs):
        return self._fn(*args, **kwargs)

    async def aio(self, *args, **kwargs):
        return self._fn(*args, **kwargs)


class _FakeDict:
    """In-memory stand-in for modal.Dict with the subset of the interface
    app.py's routes use: `.get(key, default)`, `__getitem__`, `__setitem__`,
    `__delitem__`, `.items()`, the atomic `.put(key, val,
    skip_if_exists=True)` used by `_claim_token`, `.pop(key)`, and the
    `.put.aio` / `.pop.aio` async variants used by the async request
    handlers."""

    def __init__(self):
        self._data = {}
        self.put = _AioBridge(self._put)
        self.pop = _AioBridge(self._pop)

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self._data[key] = value

    def __delitem__(self, key):
        del self._data[key]

    def items(self):
        return self._data.items()

    def _put(self, key, value, *, skip_if_exists: bool = False) -> bool:
        if skip_if_exists and key in self._data:
            return False
        self._data[key] = value
        return True

    def _pop(self, key, default=None):
        return self._data.pop(key, default)


class _FakeSpawnResult:
    object_id = "fake-call-id"


class _FakeSpawnFunction:
    """Stand-in for a modal.Function; records calls to `.spawn()` instead
    of dispatching a real remote container. Exposes `.spawn.aio` too, since
    the async request handlers call the async variant."""

    def __init__(self):
        self.calls = []
        self.spawn = _AioBridge(self._spawn)

    def _spawn(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return _FakeSpawnResult()


@pytest.fixture
def client(monkeypatch):
    import app as backend_app

    monkeypatch.setattr(backend_app, "paper_tokens_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_token_claims_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_token_index_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "rate_dict", {})
    monkeypatch.setattr(backend_app, "customer_lifecycle_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "lifecycle_optout_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "referral_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "buyer_ledger_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "referral_rewards_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "feedback_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "review_spend_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_review_pipeline", _FakeSpawnFunction())
    monkeypatch.setattr(backend_app, "adjacent_tool_pipeline", _FakeSpawnFunction())

    fastapi_app = backend_app.web.local()
    return TestClient(fastapi_app), backend_app


def _register(backend_app, *, product_key="paper-review-standard", session_id="sess-1"):
    """Directly seed a paper_tokens_dict entry the way register-token would,
    bypassing the webhook-secret auth (that auth path itself is trivial and
    not the focus of this coverage)."""
    product_cfg = backend_app.PAID_PRODUCTS[product_key]
    token = "tok-" + session_id
    entry = {
        "tokens": [token],
        "product_key": product_key,
        "product_cfg": product_cfg,
        "email": "buyer@example.com",
        "amount_paid": product_cfg.get("amount", 0),
        "redeemed": False,
        "consumed_tokens": [],
        "created_at": time.time(),
        "expires_at": time.time() + 7 * 24 * 3600,
    }
    backend_app.paper_tokens_dict[session_id] = entry
    return token


PDF_BYTES = b"%PDF-1.4\n%fake pdf content for tests\n%%EOF"


# ---------------------------------------------------------------------------
# register-token
# ---------------------------------------------------------------------------

def test_register_token_requires_webhook_secret(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    r = http.post(
        "/paper-review/register-token",
        json={"session_id": "s1", "product": "paper-review-standard"},
        headers={"x-webhook-secret": "wrong-secret"},
    )
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


def test_register_token_rejects_unknown_product(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    r = http.post(
        "/paper-review/register-token",
        json={"session_id": "s1", "product": "not-a-real-product"},
        headers={"x-webhook-secret": "correct-secret"},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "unknown_product"


def test_register_token_mints_and_is_idempotent(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    headers = {"x-webhook-secret": "correct-secret"}
    payload = {
        "session_id": "s1",
        "product": "paper-review-standard",
        "email": "a@b.com",
        "amount_paid": backend_app.PAID_PRODUCTS["paper-review-standard"]["amount"],
    }

    r1 = http.post("/paper-review/register-token", json=payload, headers=headers)
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["status"] == "registered"
    assert len(body1["tokens"]) == 1

    # Re-registering the same session_id must return the same tokens, not mint new ones.
    r2 = http.post("/paper-review/register-token", json=payload, headers=headers)
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["status"] == "exists"
    assert body2["tokens"] == body1["tokens"]


def _ref_headers(monkeypatch):
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    monkeypatch.setenv("SUBSCRIBE_SECRET", "test-secret")
    return {"x-webhook-secret": "correct-secret"}


def test_register_token_no_longer_runs_the_edu_credit(client, monkeypatch):
    """The .edu $2 credit was retired with referrals for every product (2026-11-05): a .edu buyer with a live code
    gets no promo-code mint, and the purchase email carries the buyer's own referral link instead."""
    http, backend_app = client
    headers = _ref_headers(monkeypatch)
    referrer_email = "referrer@example.com"
    code = backend_app._paper_referral_code(referrer_email)
    backend_app.referral_dict[code] = referrer_email
    calls, mails = [], []

    async def _fake_credit(referrer, referee):
        calls.append((referrer, referee))

    async def _fake_send(_client, **kw):
        mails.append(kw)
        return {"status": "ok"}
    monkeypatch.setattr(backend_app, "_credit_referral", _fake_credit)
    from latextools import delivery
    monkeypatch.setattr(delivery, "send_email", _fake_send)
    payload = {
        "session_id": "s-edu-referral", "product": "paper-review-standard", "email": "student@school.edu",
        "amount_paid": backend_app.PAID_PRODUCTS["paper-review-standard"]["amount"], "referral_code": code,
    }
    r = http.post("/paper-review/register-token", json=payload, headers=headers)
    assert r.status_code == 200
    assert calls == []
    own = backend_app._paper_referral_code("student@school.edu")
    assert backend_app.referral_dict.get(own) == "student@school.edu"
    assert mails and f"https://purplelink.llc/?ref={own}" in mails[0]["html"]


def test_referral_register_requires_the_secret(client, monkeypatch):
    http, _ = client
    _ref_headers(monkeypatch)
    r = http.post("/referral/register", json={"session_id": "cs_1", "email": "a@b.com"},
                  headers={"x-webhook-secret": "wrong"})
    assert r.status_code == 401


def test_referral_register_records_pending_reward_and_returns_link(client, monkeypatch):
    http, backend_app = client
    headers = _ref_headers(monkeypatch)
    referrer = "referrer@example.com"
    code = backend_app._paper_referral_code(referrer)
    backend_app.referral_dict[code] = referrer
    r = http.post("/referral/register", headers=headers, json={
        "session_id": "cs_friend1", "email": "friend@gmail.com", "product": "moderntex",
        "amount_paid": 1599, "referral_code": code})
    body = r.json()
    assert r.status_code == 200 and body["referral"] == "pending"
    own = backend_app._paper_referral_code("friend@gmail.com")
    assert body["code"] == own and body["link"] == f"https://purplelink.llc/?ref={own}"
    assert backend_app.referral_dict.get(own) == "friend@gmail.com"
    item = backend_app.referral_rewards_dict.get("rw:cs_friend1")
    assert item["referrer_email"] == referrer and item["state"] == "pending"
    assert backend_app.buyer_ledger_dict.get("friend@gmail.com")["first_session"] == "cs_friend1"


def test_referral_register_skips_self_small_and_subscription_orders(client, monkeypatch):
    http, backend_app = client
    headers = _ref_headers(monkeypatch)
    me = "person@school.edu"
    code = backend_app._paper_referral_code(me)
    backend_app.referral_dict[code] = me
    cases = [
        ({"email": "Person@School.EDU", "product": "moderntex", "amount_paid": 1999}, "same_email"),
        ({"email": "other@x.com", "product": "cover-letter", "amount_paid": 160}, "below_minimum"),
        ({"email": "other2@x.com", "product": "paper-review-annual", "amount_paid": 7900}, "subscription"),
        ({"email": "other3@x.com", "product": "moderntex", "amount_paid": 1999, "referral_code": "0123456789"},
         "unknown_code"),
    ]
    for i, (extra, want) in enumerate(cases):
        body = {"session_id": f"cs_case{i}", "referral_code": code, **extra}
        r = http.post("/referral/register", headers=headers, json=body)
        assert r.json()["referral"] == want, (extra, r.json())
    assert not [k for k, _ in backend_app.referral_rewards_dict.items() if str(k).startswith("rw:")]


def test_referral_check_reports_known_codes_only(client, monkeypatch):
    http, backend_app = client
    headers = _ref_headers(monkeypatch)
    code = backend_app._paper_referral_code("a@b.com")
    backend_app.referral_dict[code] = "a@b.com"
    assert http.get(f"/referral/check?code={code}", headers=headers).json() == {"valid": True}
    assert http.get("/referral/check?code=0000000000", headers=headers).json() == {"valid": False}
    assert http.get("/referral/check?code=NOTHEX", headers=headers).json() == {"valid": False}


def test_register_token_rejects_amount_mismatch(client, monkeypatch):
    """Defense-in-depth: if the Netlify Stripe webhook ever mismaps a
    price_id to the wrong product_key (e.g. sends the 5-pack's product_key
    with the 20-pack's charged amount, or vice versa), register-token must
    refuse to mint tokens rather than silently minting the wrong quantity."""
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    headers = {"x-webhook-secret": "correct-secret"}
    payload = {
        "session_id": "s-mismatch",
        "product": "paper-review-pack-5",
        "email": "a@b.com",
        # Actual charge for the 20-pack, but product_key claims the 5-pack.
        "amount_paid": backend_app.PAID_PRODUCTS["paper-review-pack-20"]["amount"],
    }

    r = http.post("/paper-review/register-token", json=payload, headers=headers)
    assert r.status_code == 400
    assert r.json()["error"] == "amount_mismatch"
    assert "s-mismatch" not in backend_app.paper_tokens_dict._data


@pytest.mark.parametrize("paid", [0, 450])
def test_register_token_accepts_discounted_order(client, monkeypatch, paid):
    """A promotion code lowers what was paid (to 0 for a 100%-off code). The list price still matches the
    product, so the order gets its token: before 2026-10-23 it was refused as amount_mismatch."""
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    price = backend_app.PAID_PRODUCTS["paper-review-standard"]["amount"]
    r = http.post("/paper-review/register-token", headers={"x-webhook-secret": "correct-secret"}, json={
        "session_id": f"s-disc-{paid}", "product": "paper-review-standard", "email": "a@b.com",
        "amount_paid": paid, "amount_subtotal": price,
    })
    assert r.status_code == 200, r.text
    assert f"s-disc-{paid}" in backend_app.paper_tokens_dict._data


@pytest.mark.parametrize("subtotal,paid", [(3800, 0), (900, 1000)])
def test_register_token_rejects_wrong_list_price_or_overpayment(client, monkeypatch, subtotal, paid):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    r = http.post("/paper-review/register-token", headers={"x-webhook-secret": "correct-secret"}, json={
        "session_id": "s-bad", "product": "paper-review-standard", "email": "a@b.com",
        "amount_paid": paid, "amount_subtotal": subtotal,
    })
    assert r.status_code == 400 and r.json()["error"] == "amount_mismatch"


@pytest.mark.parametrize("product,subtotal,ok", [
    ("paper-review-standard", 900, True),     # a session opened at the old $9 and paid after the reprice
    ("paper-review-standard", 1400, True),
    ("paper-review-pack-5", 3800, True),
    ("paper-review-pack-5", 15000, False),    # another product's legacy price is still a mismatch
    ("revision-review", 1200, False),
])
def test_register_token_accepts_the_pre_reprice_amount(client, monkeypatch, product, subtotal, ok):
    """2026-11-13 reprice: legacy_amounts keeps old-price checkout sessions delivering, and nothing else."""
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    sid = f"s-legacy-{product}-{subtotal}"
    r = http.post("/paper-review/register-token", headers={"x-webhook-secret": "correct-secret"}, json={
        "session_id": sid, "product": product, "email": "a@b.com",
        "amount_paid": subtotal, "amount_subtotal": subtotal,
    })
    if ok:
        assert r.status_code == 200, r.text
        assert len(backend_app.paper_tokens_dict._data[sid]["tokens"]) == backend_app.PAID_PRODUCTS[product]["qty"]
    else:
        assert r.status_code == 400 and r.json()["error"] == "amount_mismatch"


def test_register_token_rejects_out_of_bounds_qty(client, monkeypatch):
    """Defense-in-depth: PAID_PRODUCTS qty is static today (1, 5, or 20), but
    the catalog comment notes entries can be overridden by env vars at
    deploy time. If a misconfigured override ever pushed qty past
    MAX_PACK_QTY, register-token must refuse to mint/email that many tokens
    rather than doing it unbounded inside the webhook handler."""
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    headers = {"x-webhook-secret": "correct-secret"}

    bogus_qty = backend_app.MAX_PACK_QTY + 1
    bogus_cfg = dict(backend_app.PAID_PRODUCTS["paper-review-pack-20"])
    bogus_cfg["qty"] = bogus_qty
    monkeypatch.setitem(backend_app.PAID_PRODUCTS, "paper-review-pack-20", bogus_cfg)

    payload = {
        "session_id": "s-huge-pack",
        "product": "paper-review-pack-20",
        "email": "a@b.com",
        "amount_paid": bogus_cfg["amount"],
    }

    r = http.post("/paper-review/register-token", json=payload, headers=headers)
    assert r.status_code == 500
    assert r.json()["error"] == "invalid_product_qty"
    assert "s-huge-pack" not in backend_app.paper_tokens_dict._data


# ---------------------------------------------------------------------------
# redeem-session
# ---------------------------------------------------------------------------

def test_redeem_session_unknown_session_is_pending(client):
    http, backend_app = client
    r = http.post("/paper-review/redeem-session", json={"session_id": "does-not-exist"})
    assert r.status_code == 404
    assert r.json()["error"] == "pending"


def test_redeem_session_expired(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-expired")
    entry = backend_app.paper_tokens_dict["s-expired"]
    entry["expires_at"] = time.time() - 1
    backend_app.paper_tokens_dict["s-expired"] = entry

    r = http.post("/paper-review/redeem-session", json={"session_id": "s-expired"})
    assert r.status_code == 410
    assert r.json()["error"] == "expired"


def test_redeem_session_expired_entry_is_purged_not_left_for_modal_ttl(client):
    """The app must actively delete logically-expired entries from
    paper_tokens_dict / paper_token_index_dict on its own clock, rather
    than relying on modal.Dict's independent inactivity-based eviction
    (which resets on any read/write and can't be trusted to match
    `expires_at`). Regression test for the TTL-enforcement gap."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-expired-purge")
    backend_app.paper_token_index_dict[token] = "s-expired-purge"
    entry = backend_app.paper_tokens_dict["s-expired-purge"]
    entry["expires_at"] = time.time() - 1
    backend_app.paper_tokens_dict["s-expired-purge"] = entry

    r = http.post("/paper-review/redeem-session", json={"session_id": "s-expired-purge"})
    assert r.status_code == 410

    assert backend_app.paper_tokens_dict.get("s-expired-purge") is None
    assert backend_app.paper_token_index_dict.get(token) is None


def test_sweep_expired_paper_tokens_purges_untouched_entries(client):
    """Entries whose expires_at has passed must be purged by the scheduled
    sweep even when no one ever hits /redeem-session or /submit for them
    (the reactive checks there can't help if the buyer never comes back).
    Regression test for the missing-cron TTL-enforcement gap."""
    http, backend_app = client

    expired_token = _register(backend_app, session_id="s-sweep-expired")
    backend_app.paper_token_index_dict[expired_token] = "s-sweep-expired"
    entry = backend_app.paper_tokens_dict["s-sweep-expired"]
    entry["expires_at"] = time.time() - 1
    backend_app.paper_tokens_dict["s-sweep-expired"] = entry

    live_token = _register(backend_app, session_id="s-sweep-live")
    backend_app.paper_token_index_dict[live_token] = "s-sweep-live"

    purged = backend_app.sweep_expired_paper_tokens()

    assert purged == 1
    assert backend_app.paper_tokens_dict.get("s-sweep-expired") is None
    assert backend_app.paper_token_index_dict.get(expired_token) is None
    # Unexpired entries are left alone.
    assert backend_app.paper_tokens_dict.get("s-sweep-live") is not None
    assert backend_app.paper_token_index_dict.get(live_token) == "s-sweep-live"


def test_sweep_stale_paper_jobs_purges_error_and_unpolled_entries(client):
    """paper_jobs_dict entries older than PAPER_JOB_TTL_SECONDS must be
    purged by the scheduled sweep even when they never reach the
    status=='done' + result_md retrieval path in /paper-review/status
    (pipeline error, or the buyer simply never polls again). Regression
    test for the missing-cron TTL-enforcement gap on job entries."""
    http, backend_app = client

    stale_cutoff = time.time() - backend_app.PAPER_JOB_TTL_SECONDS - 1

    # A job that ended in status == "error" (pipeline exception) — never
    # cleaned up by the "done" branch in /paper-review/status.
    backend_app.paper_jobs_dict["tok-stale-error"] = {
        "status": "error", "stage": "error", "progress_pct": 0,
        "started_at": stale_cutoff, "product": "paper-review",
        "error": "boom",
    }
    # A job that's still nominally "running"/"queued" because the buyer
    # never polled it to completion.
    backend_app.paper_jobs_dict["tok-stale-unpolled"] = {
        "status": "queued", "stage": "queued", "progress_pct": 0,
        "started_at": stale_cutoff, "product": "paper-review",
    }
    # A fresh, still-in-flight job must be left alone.
    backend_app.paper_jobs_dict["tok-fresh-running"] = {
        "status": "running", "stage": "reviewing", "progress_pct": 40,
        "started_at": time.time(), "product": "paper-review",
    }
    # A fresh "done" job (e.g. buyer hasn't polled the result yet) must
    # also be left alone even though it's already completed.
    backend_app.paper_jobs_dict["tok-fresh-done"] = {
        "status": "done", "stage": "done", "progress_pct": 100,
        "started_at": time.time(), "product": "paper-review",
        "result_md": "# Review",
    }

    purged = backend_app.sweep_stale_paper_jobs()

    assert purged == 1
    assert backend_app.paper_jobs_dict.get("tok-stale-error") is None
    # A paid job that never ran is closed as failed first (replacement and email), then deleted on its own clock.
    assert backend_app.paper_jobs_dict.get("tok-stale-unpolled")["status"] == "error"
    assert backend_app.paper_jobs_dict.get("tok-fresh-running") is not None
    assert backend_app.paper_jobs_dict.get("tok-fresh-done") is not None


def test_sweep_stale_paper_jobs_purges_delivered_entries_past_grace_window(client):
    """A job that was delivered (delivered_at set) but never polled again
    must be purged once PAPER_RESULT_GRACE_SECONDS has elapsed since
    delivery — not left to sit for the full PAPER_JOB_TTL_SECONDS."""
    http, backend_app = client

    old_start = time.time() - backend_app.PAPER_JOB_TTL_SECONDS - 1
    stale_delivery = time.time() - backend_app.PAPER_RESULT_GRACE_SECONDS - 1

    # Delivered long ago (past grace window) but started recently enough
    # that the old started_at-only TTL check would have left it alone.
    backend_app.paper_jobs_dict["tok-delivered-stale"] = {
        "status": "done", "stage": "done", "progress_pct": 100,
        "started_at": time.time(), "product": "paper-review",
        "result_md": "# Review", "delivered_at": stale_delivery,
    }
    # Delivered recently — must be left alone even though started_at is old.
    backend_app.paper_jobs_dict["tok-delivered-fresh"] = {
        "status": "done", "stage": "done", "progress_pct": 100,
        "started_at": old_start, "product": "paper-review",
        "result_md": "# Review", "delivered_at": time.time(),
    }

    purged = backend_app.sweep_stale_paper_jobs()

    assert purged == 1
    assert backend_app.paper_jobs_dict.get("tok-delivered-stale") is None
    assert backend_app.paper_jobs_dict.get("tok-delivered-fresh") is not None


def test_submit_expired_token_entry_is_purged(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-expired-submit-purge")
    entry = backend_app.paper_tokens_dict["s-expired-submit-purge"]
    entry["expires_at"] = time.time() - 1
    backend_app.paper_tokens_dict["s-expired-submit-purge"] = entry

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 410
    assert r.json()["error"] == "expired"
    assert backend_app.paper_tokens_dict.get("s-expired-submit-purge") is None


def test_redeem_session_all_used(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-used")
    entry = backend_app.paper_tokens_dict["s-used"]
    entry["consumed_tokens"] = [token]
    backend_app.paper_tokens_dict["s-used"] = entry

    r = http.post("/paper-review/redeem-session", json={"session_id": "s-used"})
    assert r.status_code == 409
    assert r.json()["error"] == "all_used"


def test_redeem_session_ok(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-ok")

    r = http.post("/paper-review/redeem-session", json={"session_id": "s-ok"})
    assert r.status_code == 200
    body = r.json()
    assert body["token"] == token
    assert body["status"] == "ok"
    assert backend_app.paper_tokens_dict["s-ok"]["redeemed"] is True


def test_redeem_session_by_token_ok(client):
    """Regression test: the pack success page's "Use this token" link
    (site/tools/paper-review/packs/success.js) sends a saved token, not the
    original Stripe session_id, to /tools/paper-review/upload/. The upload
    page's redeem call must be able to look the entry up by that token
    alone so a returning volume-pack buyer can self-serve a second (or
    third...) review without re-running checkout."""
    http, backend_app = client
    tokens = _register_volume_pack(backend_app, session_id="s-pack-direct", qty=5)
    second_token = tokens[1]

    r = http.post("/paper-review/redeem-session", json={"token": second_token})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert second_token in body["unused_tokens"]
    assert backend_app.paper_tokens_dict["s-pack-direct"]["redeemed"] is True


def test_redeem_session_by_token_already_used(client):
    http, backend_app = client
    tokens = _register_volume_pack(backend_app, session_id="s-pack-used", qty=5)
    used_token = tokens[0]
    entry = backend_app.paper_tokens_dict["s-pack-used"]
    entry["consumed_tokens"] = [used_token]
    backend_app.paper_tokens_dict["s-pack-used"] = entry

    r = http.post("/paper-review/redeem-session", json={"token": used_token})
    assert r.status_code == 409
    body = r.json()
    assert body["error"] == "already_used"
    assert body["status_url"] == "/tools/paper-review/status/?token=" + used_token
    assert body["detail"] and "pack" not in body["detail"].lower()


def test_redeem_session_by_unknown_token_is_pending(client):
    http, backend_app = client
    r = http.post("/paper-review/redeem-session", json={"token": "does-not-exist"})
    assert r.status_code == 404
    assert r.json()["error"] == "pending"


def test_redeem_session_missing_both_session_id_and_token(client):
    http, backend_app = client
    r = http.post("/paper-review/redeem-session", json={})
    assert r.status_code == 400
    assert r.json()["error"] == "missing_session_id"


def test_redeem_session_is_rate_limited(client):
    """Regression test: lookups that find no order are throttled per IP, so a
    script can't hammer the endpoint guessing session_id values."""
    http, backend_app = client

    for _ in range(backend_app.REDEEM_MISSES_PER_HOUR):
        r = http.post("/paper-review/redeem-session", json={"session_id": "does-not-exist"})
        assert r.status_code == 404  # still under the cap; normal "pending" response

    r = http.post("/paper-review/redeem-session", json={"session_id": "does-not-exist"})
    assert r.status_code == 429
    body = r.json()
    assert body["error"] == "rate_limited"
    assert 1 <= body["retry_after"] <= 3600
    assert r.headers["Retry-After"] == str(body["retry_after"])


def test_redeem_session_paid_lookups_survive_exhausted_miss_limit(client):
    """A lab behind one campus NAT: after the shared IP has used up its miss
    limit (other buyers' retries, a bot), a buyer with a real paid session
    still gets their links. Paid lookups never count toward the miss limit."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-nat-buyer")

    for _ in range(backend_app.REDEEM_MISSES_PER_HOUR):
        http.post("/paper-review/redeem-session", json={"session_id": "does-not-exist"})
    assert http.post("/paper-review/redeem-session", json={"session_id": "does-not-exist"}).status_code == 429

    for _ in range(backend_app.core.DAILY_LIMIT + 5):  # more than the old flat 25/day
        r = http.post("/paper-review/redeem-session", json={"session_id": "s-nat-buyer"})
        assert r.status_code == 200
        assert r.json()["token"] == token


def test_redeem_session_daily_miss_limit(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setattr(backend_app, "REDEEM_MISSES_PER_DAY", 3)
    for _ in range(3):
        assert http.post("/paper-review/redeem-session", json={}).status_code == 400
    r = http.post("/paper-review/redeem-session", json={})
    assert r.status_code == 429
    assert r.json()["error"] == "rate_limited"
    assert 1 <= r.json()["retry_after"] <= 86400


def test_redeem_session_hourly_ceiling_covers_paid_lookups(client, monkeypatch):
    """The high hourly ceiling still bounds an IP that repeats valid lookups."""
    http, backend_app = client
    monkeypatch.setattr(backend_app, "REDEEM_LOOKUPS_PER_HOUR", 4)
    _register(backend_app, session_id="s-ceiling")
    for _ in range(4):
        assert http.post("/paper-review/redeem-session", json={"session_id": "s-ceiling"}).status_code == 200
    r = http.post("/paper-review/redeem-session", json={"session_id": "s-ceiling"})
    assert r.status_code == 429
    assert r.json()["error"] == "rate_limited"


# ---------------------------------------------------------------------------
# invoice
# ---------------------------------------------------------------------------

def test_invoice_is_rate_limited(client):
    """Regression test: /paper-review/invoice must be throttled per-IP like
    every other paid POST endpoint (_enforce_rate_limit). Each call chains
    several Stripe API requests plus an email send, so an unthrottled loop
    replaying a known/leaked session_id could generate unlimited real
    invoices and burn Stripe API quota shared with the checkout/webhook
    flow."""
    http, backend_app = client

    for _ in range(backend_app.core.DAILY_LIMIT):
        r = http.post(
            "/paper-review/invoice",
            json={"session_id": "does-not-exist", "token": "tok-does-not-exist"},
        )
        assert r.status_code == 404  # still under the cap; normal "unknown_session" response

    r = http.post(
        "/paper-review/invoice",
        json={"session_id": "does-not-exist", "token": "tok-does-not-exist"},
    )
    assert r.status_code == 429
    assert r.json()["error"] == "rate_limited"


def test_invoice_requires_token_field(client):
    """IDOR regression: session_id alone must not be sufficient to fetch a
    billing invoice. session_id is embedded in the post-checkout success URL
    (?session_id=...) and can leak via browser history/Referer/screenshots,
    so the endpoint must additionally require proof of possession of the
    associated job token, like every submit/redeem endpoint does."""
    http, backend_app = client
    _register(backend_app, session_id="sess-invoice-1")

    r = http.post("/paper-review/invoice", json={"session_id": "sess-invoice-1"})
    assert r.status_code == 400
    assert r.json()["error"] == "missing_token"


def test_invoice_rejects_session_id_with_wrong_or_unknown_token(client):
    """IDOR regression: an attacker who only knows a leaked session_id (and
    not the real job token) must be rejected, not granted the invoice."""
    http, backend_app = client
    _register(backend_app, session_id="sess-invoice-2")

    r = http.post(
        "/paper-review/invoice",
        json={"session_id": "sess-invoice-2", "token": "not-the-real-token"},
    )
    assert r.status_code == 403
    assert r.json()["error"] == "invalid_token"


def test_invoice_stripe_lookup_failure_does_not_leak_raw_stripe_body(client, monkeypatch):
    """Regression test: when the Stripe Checkout Session lookup fails,
    the endpoint must not echo Stripe's raw response body (which can
    contain internal error codes/messages not meant for end users) back
    to an unauthenticated caller. It should log the detail server-side
    and return only a generic error code."""
    http, backend_app = client

    session_id = "sess-leak-check"
    token = _register(backend_app, session_id=session_id)

    secret_looking_body = (
        '{"error": {"message": "No such customer: \'cus_SECRETSQUIRREL123\' '
        'internal_trace_id=abc-super-secret-456", "type": "invalid_request_error"}}'
    )

    class _FakeStripeResp:
        status_code = 400
        text = secret_looking_body

        def json(self):
            import json as _json
            return _json.loads(self.text)

    class _FakeStripeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, *args, **kwargs):
            return _FakeStripeResp()

        async def post(self, *args, **kwargs):
            return _FakeStripeResp()

    monkeypatch.setitem(backend_app.os.environ, "STRIPE_SECRET_KEY", "sk_test_fake")

    import httpx as real_httpx
    monkeypatch.setattr(real_httpx, "AsyncClient", lambda *a, **kw: _FakeStripeClient())

    import logging
    caplog_records = []

    class _CaptureHandler(logging.Handler):
        def emit(self, record):
            caplog_records.append(record.getMessage())

    handler = _CaptureHandler()
    backend_app.logger.addHandler(handler)
    try:
        r = http.post("/paper-review/invoice", json={"session_id": session_id, "token": token})
    finally:
        backend_app.logger.removeHandler(handler)

    assert r.status_code == 502
    body = r.json()
    assert body == {"error": "stripe_lookup_failed"}
    assert "SECRETSQUIRREL123" not in r.text
    assert "internal_trace_id" not in r.text

    # The raw Stripe detail should still be captured server-side for debugging.
    assert any("SECRETSQUIRREL123" in msg for msg in caplog_records)


# ---------------------------------------------------------------------------
# journals
# ---------------------------------------------------------------------------

def test_journals_is_rate_limited(client):
    """Regression test: /paper-review/journals must be throttled per-IP
    like every other paper-review endpoint (_enforce_rate_limit), for
    consistency even though it only serves static in-memory data."""
    http, backend_app = client

    for _ in range(backend_app.core.DAILY_LIMIT):
        r = http.get("/paper-review/journals", params={"domain": "general"})
        assert r.status_code == 200
        assert "journals" in r.json()

    r = http.get("/paper-review/journals", params={"domain": "general"})
    assert r.status_code == 429
    assert r.json()["error"] == "rate_limited"


# ---------------------------------------------------------------------------
# submit
# ---------------------------------------------------------------------------

def test_submit_unknown_token(client):
    http, backend_app = client
    r = http.post(
        "/paper-review/submit",
        data={"token": "no-such-token", "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 404
    assert r.json()["error"] == "unknown_token"


def test_submit_already_used_token(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-already-used")
    entry = backend_app.paper_tokens_dict["s-already-used"]
    entry["consumed_tokens"] = [token]
    backend_app.paper_tokens_dict["s-already-used"] = entry

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 409
    body = r.json()
    assert body["error"] == "already_used"
    assert body["status_url"] == "/tools/paper-review/status/?token=" + token
    assert body["detail"]
    # Must not have spawned a billable pipeline run.
    assert backend_app.paper_review_pipeline.calls == []


def test_submit_expired_token(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-expired-submit")
    entry = backend_app.paper_tokens_dict["s-expired-submit"]
    entry["expires_at"] = time.time() - 1
    backend_app.paper_tokens_dict["s-expired-submit"] = entry

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 410
    assert r.json()["error"] == "expired"
    assert backend_app.paper_review_pipeline.calls == []


def test_submit_wrong_product_token_rejected(client):
    """A token minted for an adjacent tool (e.g. cover-letter) must not be
    usable against the paper-review submit endpoint."""
    http, backend_app = client
    token = _register(backend_app, product_key="cover-letter", session_id="s-wrong-product")

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "wrong_product"
    assert backend_app.paper_review_pipeline.calls == []


def test_score_submit_rejects_non_paper_review_token(client):
    """Regression test for the confirmed cross-product defect: /score/submit
    (AI-SCoRe) delegated straight into paper_review_submit, whose only
    category gate used a permissive default (`.get('category',
    'paper-review')`), so a token registered for an unrelated category (e.g.
    cover-letter) with a missing/mismatched category would not be reliably
    rejected. /score/submit must enforce its own explicit category check."""
    http, backend_app = client
    token = _register(backend_app, product_key="cover-letter", session_id="s-score-wrong-product")

    r = http.post(
        "/score/submit",
        data={"token": token},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "wrong_product"
    assert backend_app.paper_review_pipeline.calls == []


def test_score_submit_accepts_paper_review_token(client):
    """Baseline: a genuine paper-review token (today's only category sold for
    AI-SCoRe) is still usable on /score/submit and is dispatched with the
    'nca' domain."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-score-ok")

    r = http.post(
        "/score/submit",
        data={"token": token},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 200
    assert len(backend_app.paper_review_pipeline.calls) == 1
    args, kwargs = backend_app.paper_review_pipeline.calls[0]
    assert args[2] == "nca"  # domain positional arg


def test_submit_rejects_non_pdf_body(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-not-pdf")

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(b"not a pdf at all"), "application/pdf")},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "invalid"
    assert backend_app.paper_review_pipeline.calls == []
    # Token must remain unconsumed after a rejected upload.
    assert token not in (backend_app.paper_tokens_dict["s-not-pdf"].get("consumed_tokens") or [])


def test_submit_malformed_multipart_missing_file(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-malformed")

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        # no `file` part at all
    )
    assert r.status_code == 422  # FastAPI/Pydantic request validation error
    assert backend_app.paper_review_pipeline.calls == []


def _register_volume_pack(backend_app, *, session_id="sess-pack", qty=5,
                           product_key="paper-review-pack-5"):
    """Seed a paper_tokens_dict entry the way register-token would for a
    volume pack: one shared entry dict holding many tokens."""
    product_cfg = dict(backend_app.PAID_PRODUCTS[product_key])
    tokens = [f"tok-{session_id}-{i}" for i in range(qty)]
    entry = {
        "tokens": tokens,
        "product_key": product_key,
        "product_cfg": product_cfg,
        "email": "buyer@example.com",
        "amount_paid": product_cfg.get("amount", 0),
        "redeemed": False,
        "consumed_tokens": [],
        "created_at": time.time(),
        "expires_at": time.time() + 7 * 24 * 3600,
    }
    backend_app.paper_tokens_dict[session_id] = entry
    return tokens


def test_submit_concurrent_pack_tokens_both_recorded_no_overwrite(client, monkeypatch):
    """Regression test for the volume-pack whole-entry overwrite race.

    For 5-pack/20-pack purchases, all tokens share one `paper_tokens_dict`
    entry. Two different tokens from the same pack redeemed "concurrently"
    (e.g. two students submitting within the same second, from different
    devices) must both end up recorded in `consumed_tokens` — a naive
    read-modify-write on the whole entry would let the later write clobber
    the earlier one's bookkeeping (and, via `test_submit_already_used_token`,
    let the clobbered token be resubmitted / double-spent).

    We drive this through the real `/paper-review/submit` route (not by
    calling the closure directly, since `_consume_token` is private to the
    `web()` closure) and force the interleaving that causes the bug: both
    requests' `_lookup_token` calls return a snapshot of the entry taken
    *before* either request's `_consume_token` write lands.
    """
    http, backend_app = client
    tokens = _register_volume_pack(backend_app, session_id="sess-race", qty=5)
    tok_a, tok_b = tokens[0], tokens[1]

    # `_lookup_token`/`_consume_token` are private closures inside app.py's
    # `web()` and can't be monkeypatched directly, so we force the race at
    # the Dict layer they both read/write through: the *first* read of
    # "sess-race" per simulated request (i.e. each request's `_lookup_token`
    # call, which happens once near the top of `/paper-review/submit`,
    # before any writes) returns a frozen pre-race snapshot — exactly as if
    # both HTTP requests' initial reads happened before either request's
    # `_consume_token` write landed. Subsequent reads (e.g. the re-fetch
    # inside a fixed `_consume_token`) see live data, same as a real
    # Modal Dict would once a write has actually landed. `__setitem__`
    # writes through to real storage so we can assert on final state.
    import copy as _copy
    real_dict = backend_app.paper_tokens_dict
    stale_snapshot = dict(real_dict.get("sess-race"))
    stale_reads_remaining = [2]  # one per concurrent "request"

    class _StaleReadDict:
        def _maybe_stale(self, key):
            if key == "sess-race" and stale_reads_remaining[0] > 0:
                stale_reads_remaining[0] -= 1
                # Deep-copy so each simulated concurrent read gets its own
                # independent `consumed_tokens` list, not a shared reference.
                return _copy.deepcopy(stale_snapshot)
            return None

        def get(self, key, default=None):
            stale = self._maybe_stale(key)
            if stale is not None:
                return stale
            return real_dict.get(key, default)

        def __getitem__(self, key):
            return real_dict[key]

        def __setitem__(self, key, value):
            real_dict[key] = value

        def __delitem__(self, key):
            del real_dict[key]

        def items(self):
            out = []
            for k, v in real_dict.items():
                if k == "sess-race":
                    stale = self._maybe_stale(k)
                    out.append((k, stale if stale is not None else v))
                else:
                    out.append((k, v))
            return out

        def put(self, key, value, *, skip_if_exists=False):
            return real_dict.put(key, value, skip_if_exists=skip_if_exists)

    monkeypatch.setattr(backend_app, "paper_tokens_dict", _StaleReadDict())

    r_a = http.post(
        "/paper-review/submit",
        data={"token": tok_a, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    r_b = http.post(
        "/paper-review/submit",
        data={"token": tok_b, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )

    assert r_a.status_code == 200
    assert r_b.status_code == 200
    # Both pipeline runs were legitimately distinct tokens, so both spawn.
    assert len(backend_app.paper_review_pipeline.calls) == 2

    final_consumed = set(real_dict["sess-race"]["consumed_tokens"])
    assert final_consumed == {tok_a, tok_b}, (
        "both concurrently-consumed pack tokens must be recorded even though "
        f"each request read a stale pre-race entry snapshot; got {final_consumed}"
    )


def test_submit_success_spawns_pipeline_and_consumes_token(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-success")

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["token"] == token
    assert body["status_url"] == f"/paper-review/status?token={token}"

    assert len(backend_app.paper_review_pipeline.calls) == 1
    assert token in backend_app.paper_tokens_dict["s-success"]["consumed_tokens"]

    # A second submit with the same token must now be rejected.
    r2 = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r2.status_code == 409
    assert r2.json()["error"] == "already_used"
    assert len(backend_app.paper_review_pipeline.calls) == 1  # still just the one spawn


def test_submit_spawn_failure_does_not_consume_token(client, monkeypatch):
    """If `paper_review_pipeline.spawn()` raises (e.g. Modal control-plane
    error, container pool exhausted), the customer's token must NOT be
    marked consumed and must remain resubmittable — otherwise a paid
    credit is silently burned with no pipeline ever having run."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-spawn-fail")

    def _boom(*args, **kwargs):
        raise RuntimeError("modal control-plane unavailable")

    monkeypatch.setattr(backend_app.paper_review_pipeline, "spawn", _AioBridge(_boom))

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 500
    assert r.json()["error"] == "spawn_failed"

    # Token must not be recorded as consumed.
    assert token not in (backend_app.paper_tokens_dict["s-spawn-fail"].get("consumed_tokens") or [])
    # The stuck 'queued' job entry must be rolled back, not left dangling.
    assert backend_app.paper_jobs_dict.get(token) is None
    # The CAS claim must be released so a retry isn't rejected as already_used.
    assert backend_app.paper_token_claims_dict.get(token) is None

    # Restore a working spawn and confirm the token can now be resubmitted
    # successfully (this is the whole point of releasing the claim).
    monkeypatch.setattr(backend_app, "paper_review_pipeline", _FakeSpawnFunction())
    r2 = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r2.status_code == 200
    assert len(backend_app.paper_review_pipeline.calls) == 1
    assert token in backend_app.paper_tokens_dict["s-spawn-fail"]["consumed_tokens"]


def _register_cover_letter(backend_app, *, session_id="sess-cl"):
    product_cfg = backend_app.PAID_PRODUCTS["cover-letter"]
    token = "tok-" + session_id
    entry = {
        "tokens": [token],
        "product_key": "cover-letter",
        "product_cfg": product_cfg,
        "email": "buyer@example.com",
        "amount_paid": product_cfg.get("amount", 0),
        "redeemed": False,
        "consumed_tokens": [],
        "created_at": time.time(),
        "expires_at": time.time() + 7 * 24 * 3600,
    }
    backend_app.paper_tokens_dict[session_id] = entry
    return token


def test_cover_letter_submit_rejects_gibberish_abstract(client):
    """Regression test for the confirmed defect: cover_letter_submit only
    checked non-empty/<=5000 chars, so keyboard-mash or placeholder text
    (e.g. "asdf asdf asdf") passed validation and burned the paid charge on
    a low-quality LLM output. Garbage input must be rejected with 400
    before the pipeline is spawned or the token consumed."""
    http, backend_app = client
    token = _register_cover_letter(backend_app, session_id="s-adj-gibberish")

    r = http.post(
        "/cover-letter/submit",
        data={"token": token, "abstract": "asdf asdf asdf asdf asdf asdf", "journal_name": "JAIS"},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "invalid"
    assert len(backend_app.adjacent_tool_pipeline.calls) == 0
    assert token not in (backend_app.paper_tokens_dict["s-adj-gibberish"].get("consumed_tokens") or [])

    # A real abstract on the same token should still succeed afterwards.
    r2 = http.post(
        "/cover-letter/submit",
        data={
            "token": token,
            "abstract": "This paper investigates how information systems research can improve manuscript quality through automated review tooling and structured feedback loops.",
            "journal_name": "JAIS",
        },
    )
    assert r2.status_code == 200
    assert len(backend_app.adjacent_tool_pipeline.calls) == 1


def test_adjacent_submit_success_spawns_pipeline_and_consumes_token(client):
    """Baseline: a healthy /cover-letter/submit spawns the adjacent-tool
    pipeline exactly once and marks the token consumed."""
    http, backend_app = client
    token = _register_cover_letter(backend_app, session_id="s-adj-success")

    r = http.post(
        "/cover-letter/submit",
        data={"token": token, "abstract": "This paper investigates how information systems research can improve manuscript quality through automated review tooling and structured feedback loops.", "journal_name": "JAIS"},
    )
    assert r.status_code == 200
    assert len(backend_app.adjacent_tool_pipeline.calls) == 1
    assert token in backend_app.paper_tokens_dict["s-adj-success"]["consumed_tokens"]

    r2 = http.post(
        "/cover-letter/submit",
        data={"token": token, "abstract": "This paper investigates how information systems research can improve manuscript quality through automated review tooling and structured feedback loops.", "journal_name": "JAIS"},
    )
    assert r2.status_code == 409
    assert r2.json()["error"] == "already_used"
    assert len(backend_app.adjacent_tool_pipeline.calls) == 1


def test_adjacent_submit_spawn_failure_does_not_consume_token(client, monkeypatch):
    """Regression test for the confirmed defect: _start_adjacent used to call
    _consume_token() before adjacent_tool_pipeline.spawn() ran, so a token
    was burned even when the pipeline never started (e.g. a transient Modal
    control-plane error). If `.spawn()` raises, the token must NOT be
    recorded as consumed, the stuck 'queued' job entry and the CAS claim
    must both be rolled back, and the token must remain resubmittable —
    otherwise the customer's only recourse is emailing for a manual refund."""
    http, backend_app = client
    token = _register_cover_letter(backend_app, session_id="s-adj-spawn-fail")

    def _boom(*args, **kwargs):
        raise RuntimeError("modal control-plane unavailable")

    monkeypatch.setattr(backend_app.adjacent_tool_pipeline, "spawn", _AioBridge(_boom))

    r = http.post(
        "/cover-letter/submit",
        data={"token": token, "abstract": "This paper investigates how information systems research can improve manuscript quality through automated review tooling and structured feedback loops.", "journal_name": "JAIS"},
    )
    assert r.status_code == 500
    assert r.json()["error"] == "spawn_failed"

    # Token must not be recorded as consumed.
    assert token not in (backend_app.paper_tokens_dict["s-adj-spawn-fail"].get("consumed_tokens") or [])
    # The stuck 'queued' job entry must be rolled back, not left dangling.
    assert backend_app.paper_jobs_dict.get(token) is None
    # The CAS claim must be released so a retry isn't rejected as already_used.
    assert backend_app.paper_token_claims_dict.get(token) is None

    # Restore a working spawn and confirm the token can now be resubmitted
    # successfully (this is the whole point of releasing the claim).
    monkeypatch.setattr(backend_app, "adjacent_tool_pipeline", _FakeSpawnFunction())
    r2 = http.post(
        "/cover-letter/submit",
        data={"token": token, "abstract": "This paper investigates how information systems research can improve manuscript quality through automated review tooling and structured feedback loops.", "journal_name": "JAIS"},
    )
    assert r2.status_code == 200
    assert len(backend_app.adjacent_tool_pipeline.calls) == 1
    assert token in backend_app.paper_tokens_dict["s-adj-spawn-fail"]["consumed_tokens"]


def test_adjacent_submit_expired_token_rejected(client):
    """Regression test for the confirmed defect: the adjacent-tool submit
    endpoints (cover-letter, anonymity-check, citation-gap, revision-review,
    response-review) never checked `expires_at`, unlike paper_review_submit
    and redeem-session. A technically-expired token (past the 7-day TTL)
    must be rejected with 410 and must never reach _start_adjacent, even
    though the daily sweep_expired_paper_tokens cron hasn't purged it yet."""
    http, backend_app = client
    token = _register_cover_letter(backend_app, session_id="s-adj-expired")
    entry = backend_app.paper_tokens_dict["s-adj-expired"]
    entry["expires_at"] = time.time() - 1
    backend_app.paper_tokens_dict["s-adj-expired"] = entry

    r = http.post(
        "/cover-letter/submit",
        data={
            "token": token,
            "abstract": "This paper investigates how information systems research can improve manuscript quality through automated review tooling and structured feedback loops.",
            "journal_name": "JAIS",
        },
    )
    assert r.status_code == 410
    assert r.json()["error"] == "expired"
    assert len(backend_app.adjacent_tool_pipeline.calls) == 0
    # The now-expired entry must be actively purged, mirroring paper_review_submit.
    assert backend_app.paper_tokens_dict.get("s-adj-expired") is None


def _register_resume_review(backend_app, *, session_id="sess-resume"):
    product_cfg = backend_app.PAID_PRODUCTS["resume-review"]
    token = "tok-" + session_id
    entry = {
        "tokens": [token],
        "product_key": "resume-review",
        "product_cfg": product_cfg,
        "email": "buyer@example.com",
        "amount_paid": product_cfg.get("amount", 0),
        "redeemed": False,
        "consumed_tokens": [],
        "created_at": time.time(),
        "expires_at": time.time() + 7 * 24 * 3600,
    }
    backend_app.paper_tokens_dict[session_id] = entry
    return token


def test_resume_review_submit_rejects_wrong_product(client):
    http, backend_app = client
    token = _register_cover_letter(backend_app, session_id="s-resume-wrong-product")

    r = http.post(
        "/resume-review/submit",
        files={"file": ("resume.pdf", b"%PDF-1.4 fake", "application/pdf")},
        data={"token": token},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "wrong_product"
    assert len(backend_app.adjacent_tool_pipeline.calls) == 0


def test_resume_review_submit_rejects_non_pdf_docx_extension(client):
    http, backend_app = client
    token = _register_resume_review(backend_app, session_id="s-resume-bad-ext")

    r = http.post(
        "/resume-review/submit",
        files={"file": ("resume.txt", b"plain text resume", "text/plain")},
        data={"token": token},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "invalid"
    assert len(backend_app.adjacent_tool_pipeline.calls) == 0
    assert token not in (backend_app.paper_tokens_dict["s-resume-bad-ext"].get("consumed_tokens") or [])


def test_resume_review_submit_rejects_mismatched_signature(client):
    """A .docx-named file that isn't actually a ZIP-based Office document
    (wrong magic bytes) must be rejected before the pipeline is spawned."""
    http, backend_app = client
    token = _register_resume_review(backend_app, session_id="s-resume-bad-sig")

    r = http.post(
        "/resume-review/submit",
        files={"file": ("resume.docx", b"not a real docx file", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"token": token},
    )
    assert r.status_code == 400
    assert r.json()["error"] == "invalid"
    assert len(backend_app.adjacent_tool_pipeline.calls) == 0


def test_resume_review_submit_accepts_pdf_and_spawns_pipeline(client):
    http, backend_app = client
    token = _register_resume_review(backend_app, session_id="s-resume-pdf-ok")

    r = http.post(
        "/resume-review/submit",
        files={"file": ("resume.pdf", b"%PDF-1.4 fake resume content", "application/pdf")},
        data={"token": token},
    )
    assert r.status_code == 200
    assert len(backend_app.adjacent_tool_pipeline.calls) == 1
    assert token in backend_app.paper_tokens_dict["s-resume-pdf-ok"]["consumed_tokens"]
    call_args, call_kwargs = backend_app.adjacent_tool_pipeline.calls[0]
    assert call_args[1] == "resume-review"  # spawn.aio(token, product, **spawn_kwargs)
    assert call_kwargs["resume_filename"] == "resume.pdf"


def test_resume_review_submit_accepts_docx(client):
    http, backend_app = client
    token = _register_resume_review(backend_app, session_id="s-resume-docx-ok")

    # Minimal valid ZIP local-file-header signature so doc2md_signature_ok passes.
    fake_docx = b"PK\x03\x04" + b"0" * 50

    r = http.post(
        "/resume-review/submit",
        files={"file": ("resume.docx", fake_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"token": token},
    )
    assert r.status_code == 200
    assert len(backend_app.adjacent_tool_pipeline.calls) == 1


def test_register_token_populates_reverse_index(client, monkeypatch):
    """/register-token must populate paper_token_index_dict so `_lookup_token`
    (used by submit/status) is an O(1) get instead of a full scan of
    paper_tokens_dict."""
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    headers = {"x-webhook-secret": "correct-secret"}
    payload = {
        "session_id": "s-index",
        "product": "paper-review-standard",
        "email": "a@b.com",
        "amount_paid": backend_app.PAID_PRODUCTS["paper-review-standard"]["amount"],
    }

    r = http.post("/paper-review/register-token", json=payload, headers=headers)
    assert r.status_code == 200
    token = r.json()["tokens"][0]

    assert backend_app.paper_token_index_dict.get(token) == "s-index"


def test_submit_finds_token_via_reverse_index(client, monkeypatch):
    """When the reverse index has an entry, submit must resolve the token
    through it (not just via the linear-scan fallback)."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-index-lookup")
    backend_app.paper_token_index_dict["tok-s-index-lookup"] = "s-index-lookup"

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 200
    assert len(backend_app.paper_review_pipeline.calls) == 1


def test_submit_falls_back_and_backfills_index_for_preexisting_entry(client):
    """Tokens seeded directly into paper_tokens_dict without going through
    /register-token (e.g. pre-migration entries) have no reverse-index
    record yet. `_lookup_token` must still find them via the linear-scan
    fallback, and should backfill the index for next time."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-no-index")
    assert backend_app.paper_token_index_dict.get(token) is None  # not indexed yet

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 200
    assert backend_app.paper_token_index_dict.get(token) == "s-no-index"


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

def test_status_unknown_token(client):
    http, backend_app = client
    r = http.get("/paper-review/status", params={"token": "no-such-job"})
    assert r.status_code == 404
    assert r.json()["error"] == "unknown_token"


def test_status_invalid_token_too_long(client):
    http, backend_app = client
    r = http.get("/paper-review/status", params={"token": "x" * 500})
    assert r.status_code == 400
    assert r.json()["error"] == "invalid_token"


def test_status_running_job(client):
    http, backend_app = client
    backend_app.paper_jobs_dict["tok-running"] = {
        "status": "running", "stage": "l2", "progress_pct": 40,
        "product": "paper-review", "tier": "standard", "error": None,
        "layer_status": {"l1": "done"},
    }
    r = http.get("/paper-review/status", params={"token": "tok-running"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "running"
    assert body["progress_pct"] == 40


def test_status_done_job_survives_first_read(client):
    """On first successful retrieval of a completed review, the server
    keeps the job record (stamped with delivered_at) instead of deleting
    it immediately, so a dropped response / refresh / second tab can still
    retrieve the same result within the grace window."""
    http, backend_app = client
    backend_app.paper_jobs_dict["tok-done"] = {
        "status": "done", "result_md": "# Review\n\nfindings...",
        "product": "paper-review", "tier": "standard",
    }
    r = http.get("/paper-review/status", params={"token": "tok-done"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "done"
    assert body["result_md"] == "# Review\n\nfindings..."

    # Record must still be present, now stamped as delivered.
    entry = backend_app.paper_jobs_dict.get("tok-done")
    assert entry is not None
    assert entry.get("delivered_at")

    # A second poll (refresh, duplicate tab, retry) within the grace
    # window must still get the full result back.
    r2 = http.get("/paper-review/status", params={"token": "tok-done"})
    assert r2.status_code == 200
    assert r2.json()["result_md"] == "# Review\n\nfindings..."


def test_status_first_view_stamps_viewed_at_on_the_ledger(client):
    http, backend_app = client
    backend_app.usage_ledger_dict["k1"] = {"status": "done", "purchase": "p1"}
    backend_app.paper_jobs_dict["tok-v"] = {
        "status": "done", "result_md": "# Review", "product": "paper-review", "ledger_key": "k1",
    }
    assert http.get("/paper-review/status", params={"token": "tok-v"}).status_code == 200
    first = backend_app.usage_ledger_dict["k1"]["viewed_at"]
    assert first == backend_app.paper_jobs_dict.get("tok-v")["delivered_at"]
    # A refresh inside the grace window keeps the first-view time.
    assert http.get("/paper-review/status", params={"token": "tok-v"}).status_code == 200
    assert backend_app.usage_ledger_dict["k1"]["viewed_at"] == first


def test_status_serves_the_report_when_the_ledger_stamp_fails(client, monkeypatch):
    http, backend_app = client

    class _Down:
        def get(self, *a, **k):
            raise RuntimeError("ledger down")

    monkeypatch.setattr(backend_app, "usage_ledger_dict", _Down())
    backend_app.paper_jobs_dict["tok-w"] = {
        "status": "done", "result_md": "# Review", "product": "paper-review", "ledger_key": "k2",
    }
    r = http.get("/paper-review/status", params={"token": "tok-w"})
    assert r.status_code == 200 and r.json()["result_md"] == "# Review"


def test_status_without_a_ledger_key_is_unchanged(client):
    http, backend_app = client
    backend_app.paper_jobs_dict["tok-old"] = {"status": "done", "result_md": "# Review", "product": "paper-review"}
    assert http.get("/paper-review/status", params={"token": "tok-old"}).status_code == 200
    assert backend_app.usage_ledger_dict == {}


def test_status_done_job_includes_session_id_for_invoice_button(client):
    """The status page's "Get invoice for reimbursement" button only renders
    when the done payload carries session_id — and session_id is deliberately
    never present in the status page URL (see upload.js), so the backend
    must resolve it server-side from the token via the reverse index and
    include it in the completed-job payload, or the button is unreachable."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-for-invoice")
    backend_app.paper_token_index_dict[token] = "s-for-invoice"
    backend_app.paper_jobs_dict[token] = {
        "status": "done", "result_md": "# Review\n\nfindings...",
        "product": "paper-review", "tier": "standard",
    }
    r = http.get("/paper-review/status", params={"token": token})
    assert r.status_code == 200
    assert r.json()["session_id"] == "s-for-invoice"


def test_status_done_job_omits_session_id_when_unresolvable(client):
    """If the token has no resolvable session (e.g. purged/legacy record),
    the done payload must simply omit session_id rather than error — the
    frontend treats a missing session_id as "no invoice button"."""
    http, backend_app = client
    backend_app.paper_jobs_dict["tok-orphan"] = {
        "status": "done", "result_md": "# Review\n\nfindings...",
        "product": "paper-review", "tier": "standard",
    }
    r = http.get("/paper-review/status", params={"token": "tok-orphan"})
    assert r.status_code == 200
    assert "session_id" not in r.json()


def test_status_done_job_purged_after_grace_window_elapses(client):
    """Once PAPER_RESULT_GRACE_SECONDS has elapsed since delivery, the next
    poll must no longer return the result and the record must be purged."""
    http, backend_app = client
    backend_app.paper_jobs_dict["tok-stale-delivered"] = {
        "status": "done", "result_md": "# Review\n\nfindings...",
        "product": "paper-review", "tier": "standard",
        "delivered_at": time.time() - backend_app.PAPER_RESULT_GRACE_SECONDS - 1,
    }
    r = http.get("/paper-review/status", params={"token": "tok-stale-delivered"})
    assert r.status_code == 404
    assert r.json()["error"] == "unknown_token"
    assert backend_app.paper_jobs_dict.get("tok-stale-delivered") is None


def test_status_done_job_concurrent_polls_both_get_result(client):
    """Two concurrent GET /paper-review/status polls for the same token
    (double-tab, client retry, or a deliberate race) must both receive the
    full review payload — neither should lose the result to the other."""
    import asyncio

    http, backend_app = client
    backend_app.paper_jobs_dict["tok-race"] = {
        "status": "done", "result_md": "# Review\n\nsecret findings...",
        "product": "paper-review", "tier": "standard",
    }

    async def _call():
        from httpx import ASGITransport, AsyncClient

        transport = ASGITransport(app=http.app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/paper-review/status", params={"token": "tok-race"})
            return resp.status_code, resp.json()

    async def _run():
        return await asyncio.gather(_call(), _call())

    results = asyncio.run(_run())
    assert [r[0] for r in results] == [200, 200], (
        f"Both concurrent polls must get the result, not race each other out: {results}"
    )
    for _, body in results:
        assert body["result_md"] == "# Review\n\nsecret findings..."


# ---------------------------------------------------------------------------
# referral footer + code registration
# ---------------------------------------------------------------------------

def test_paper_referral_code_is_deterministic_and_namespaced(monkeypatch):
    import app as backend_app
    monkeypatch.setenv("SUBSCRIBE_SECRET", "test-secret")

    code1 = backend_app._paper_referral_code("a@b.com")
    code2 = backend_app._paper_referral_code("a@b.com")
    code3 = backend_app._paper_referral_code("different@b.com")
    assert code1 == code2
    assert code1 != code3
    assert len(code1) == 10


def test_referral_footer_contains_working_link(monkeypatch):
    import app as backend_app
    monkeypatch.setenv("SUBSCRIBE_SECRET", "test-secret")

    footer = backend_app._referral_footer_md("a@b.com")
    code = backend_app._paper_referral_code("a@b.com")
    assert f"?ref={code}" in footer
    assert "purplelink.llc/tools/paper-review/" in footer


def test_paper_review_pipeline_appends_referral_footer_and_registers_code(monkeypatch):
    import app as backend_app
    from latextools import papercheck
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "referral_dict", _FakeDict())
    monkeypatch.setenv("SUBSCRIBE_SECRET", "test-secret")

    async def _fake_run_review_pipeline(pdf_bytes, domain, on_progress=None, **kwargs):
        return {"status": "done", "result_md": "# Review\n\nfindings...",
                "structure_summary": {"title": "A Great Paper"}}

    async def _noop_send_email(*args, **kwargs):
        return {"status": "ok"}

    from latextools import delivery
    monkeypatch.setattr(papercheck, "run_review_pipeline", _fake_run_review_pipeline)
    monkeypatch.setattr(delivery, "send_email", _noop_send_email)

    token = "tok-referral-footer"
    backend_app.paper_review_pipeline.local(
        token, PDF_BYTES, "cs", tier="standard", deliver_email="buyer@example.com",
    )

    entry = backend_app.paper_jobs_dict.get(token)
    code = backend_app._paper_referral_code("buyer@example.com")
    assert f"?ref={code}" in entry["result_md"]
    assert backend_app.referral_dict.get(code) == "buyer@example.com"


# ---------------------------------------------------------------------------
# delivery-email failure must not clobber an already-persisted result
#
# paper_review_pipeline / adjacent_tool_pipeline write the finished result to
# paper_jobs_dict *before* attempting the optional confirmation email. If
# that email send raises, it must not overwrite the already-paid-for,
# already-computed result with a bare status="error" record (the job's only
# copy, since /paper-review/status deletes on first read).
# ---------------------------------------------------------------------------

def test_paper_review_pipeline_email_failure_preserves_done_result(monkeypatch):
    import app as backend_app
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())

    from latextools import papercheck, delivery

    async def _fake_run_review_pipeline(pdf_bytes, domain, on_progress=None, **kwargs):
        return {
            "status": "done",
            "result_md": "# Review\n\nfindings...",
            "structure_summary": {"title": "A Great Paper"},
        }

    async def _boom_send_email(*args, **kwargs):
        raise RuntimeError("resend unreachable")

    monkeypatch.setattr(papercheck, "run_review_pipeline", _fake_run_review_pipeline)
    monkeypatch.setattr(delivery, "send_email", _boom_send_email)

    token = "tok-email-fail"
    backend_app.paper_review_pipeline.local(
        token, PDF_BYTES, "cs", tier="standard", deliver_email="buyer@example.com",
    )

    entry = backend_app.paper_jobs_dict.get(token)
    assert entry is not None
    assert entry["status"] == "done"
    # result_md now has the referral footer appended (see
    # _referral_footer_md) — assert on the original content being intact
    # rather than an exact match against the pre-footer literal.
    assert entry["result_md"].startswith("# Review\n\nfindings...")


def test_paper_review_pipeline_job_entry_carries_the_ledger_key(monkeypatch):
    import app as backend_app
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_tokens_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_token_index_dict", _FakeDict())
    backend_app.paper_tokens_dict["sess-9"] = {"tokens": ["tok-key"], "product_key": "paper-review-pack-5"}
    backend_app.paper_token_index_dict["tok-key"] = "sess-9"

    from latextools import papercheck

    async def _fake_run_review_pipeline(pdf_bytes, domain, on_progress=None, **kwargs):
        return {"status": "done", "result_md": "# Review\n\nfindings..."}

    monkeypatch.setattr(papercheck, "run_review_pipeline", _fake_run_review_pipeline)
    backend_app.paper_review_pipeline.local("tok-key", PDF_BYTES, "cs", tier="standard")

    entry = backend_app.paper_jobs_dict.get("tok-key")
    rec = backend_app.usage_ledger_dict[entry["ledger_key"]]
    assert rec["sold_as"] == "paper-review-pack-5" and rec["attempt"] == 1 and rec["purchase"]
    # Logged as standard, but it earns the pack's per-review price; no model call ran, so no per-model cost.
    assert rec["unit_price_usd"] == 19.8 and rec["cost_by_model"] == {}


def test_adjacent_tool_pipeline_email_failure_preserves_done_result(monkeypatch):
    import app as backend_app
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())

    from latextools import paperreview_extras, delivery

    async def _fake_run_cover_letter(client_, struct, journal_name, custom_note=""):
        return {"status": "ok", "text": "Dear Editor,\n\n..."}

    async def _boom_send_email(*args, **kwargs):
        raise RuntimeError("resend unreachable")

    monkeypatch.setattr(paperreview_extras, "run_cover_letter", _fake_run_cover_letter)
    monkeypatch.setattr(delivery, "send_email", _boom_send_email)

    token = "tok-cover-letter-email-fail"
    backend_app.adjacent_tool_pipeline.local(
        token, "cover-letter",
        title_only="A Great Paper", abstract_only="We show that...",
        journal_name="Journal of Things", deliver_email="buyer@example.com",
    )

    entry = backend_app.paper_jobs_dict.get(token)
    assert entry is not None
    assert entry["status"] == "done"
    assert entry["result_md"] == "Dear Editor,\n\n..."


# ---------------------------------------------------------------------------
# send_email() returns a {"status": "ok"|"skipped"|"error", ...} dict and
# does NOT raise for expected failure modes (missing API key, invalid
# recipient, upstream HTTP error). Callers must inspect that return value
# and log a warning -- otherwise delivery can be silently broken (e.g. no
# RESEND_API_KEY in the Modal env) with zero visibility in logs/alerts.
# ---------------------------------------------------------------------------

def test_paper_review_pipeline_logs_warning_when_email_not_sent(monkeypatch, caplog):
    import app as backend_app
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())

    from latextools import papercheck, delivery

    async def _fake_run_review_pipeline(pdf_bytes, domain, on_progress=None, **kwargs):
        return {
            "status": "done",
            "result_md": "# Review\n\nfindings...",
            "structure_summary": {"title": "A Great Paper"},
        }

    async def _skipped_send_email(*args, **kwargs):
        return {"status": "skipped", "reason": "no_api_key"}

    monkeypatch.setattr(papercheck, "run_review_pipeline", _fake_run_review_pipeline)
    monkeypatch.setattr(delivery, "send_email", _skipped_send_email)

    token = "tok-email-skipped"
    with caplog.at_level("WARNING"):
        backend_app.paper_review_pipeline.local(
            token, PDF_BYTES, "cs", tier="standard", deliver_email="buyer@example.com",
        )

    entry = backend_app.paper_jobs_dict.get(token)
    assert entry["status"] == "done"
    assert any(
        "delivery email not sent" in r.message and "skipped" in r.message
        for r in caplog.records
    )


def test_adjacent_tool_pipeline_logs_warning_when_email_not_sent(monkeypatch, caplog):
    import app as backend_app
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())

    from latextools import paperreview_extras, delivery

    async def _fake_run_cover_letter(client_, struct, journal_name, custom_note=""):
        return {"status": "ok", "text": "Dear Editor,\n\n..."}

    async def _error_send_email(*args, **kwargs):
        return {"status": "error", "reason": "invalid_email"}

    monkeypatch.setattr(paperreview_extras, "run_cover_letter", _fake_run_cover_letter)
    monkeypatch.setattr(delivery, "send_email", _error_send_email)

    token = "tok-cover-letter-email-skipped"
    with caplog.at_level("WARNING"):
        backend_app.adjacent_tool_pipeline.local(
            token, "cover-letter",
            title_only="A Great Paper", abstract_only="We show that...",
            journal_name="Journal of Things", deliver_email="buyer@example.com",
        )

    entry = backend_app.paper_jobs_dict.get(token)
    assert entry["status"] == "done"
    assert any(
        "delivery email not sent" in r.message and "error" in r.message
        for r in caplog.records
    )


# ---------------------------------------------------------------------------
# Volume packs never expire
#
# The packs page, its FAQ, the packs success page and /products/ all promise
# pack tokens never expire. register-token used to give packs the same 7-day
# expires_at as single purchases, and the daily sweep then deleted the whole
# entry, so a lab's unused 20-pack vanished a week after purchase.
# ---------------------------------------------------------------------------

def test_register_token_pack_has_no_expiry(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    payload = {
        "session_id": "s-pack-noexpiry",
        "product": "paper-review-pack-5",
        "email": "lab@example.com",
        "amount_paid": backend_app.PAID_PRODUCTS["paper-review-pack-5"]["amount"],
    }
    r = http.post("/paper-review/register-token", json=payload,
                  headers={"x-webhook-secret": "correct-secret"})
    assert r.status_code == 200
    assert len(r.json()["tokens"]) == 5
    assert backend_app.paper_tokens_dict["s-pack-noexpiry"]["expires_at"] == 0


def test_register_token_single_purchase_keeps_seven_day_window(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    payload = {
        "session_id": "s-single-ttl",
        "product": "paper-review-standard",
        "email": "a@b.com",
        "amount_paid": backend_app.PAID_PRODUCTS["paper-review-standard"]["amount"],
    }
    before = time.time()
    r = http.post("/paper-review/register-token", json=payload,
                  headers={"x-webhook-secret": "correct-secret"})
    assert r.status_code == 200
    expires_at = backend_app.paper_tokens_dict["s-single-ttl"]["expires_at"]
    assert before + 7 * 24 * 3600 - 5 <= expires_at <= time.time() + 7 * 24 * 3600 + 5


def test_old_pack_token_still_redeems(client):
    http, backend_app = client
    _register_volume_pack(backend_app, session_id="s-old-pack")
    entry = backend_app.paper_tokens_dict["s-old-pack"]
    entry["expires_at"] = 0
    entry["created_at"] = time.time() - 120 * 86400
    backend_app.paper_tokens_dict["s-old-pack"] = entry

    r = http.post("/paper-review/redeem-session", json={"session_id": "s-old-pack"})
    assert r.status_code == 200


def test_sweep_keeps_unused_pack_alive_and_indexed(client):
    http, backend_app = client
    tokens = _register_volume_pack(backend_app, session_id="s-idle-pack")
    entry = backend_app.paper_tokens_dict["s-idle-pack"]
    entry["expires_at"] = 0
    entry["created_at"] = time.time() - 200 * 86400
    entry["consumed_tokens"] = [tokens[0]]
    backend_app.paper_tokens_dict["s-idle-pack"] = entry

    purged = backend_app.sweep_expired_paper_tokens()

    assert purged == 0
    assert backend_app.paper_tokens_dict.get("s-idle-pack") is not None
    for tok in tokens[1:]:
        assert backend_app.paper_token_index_dict.get(tok) == "s-idle-pack"


def test_sweep_deletes_fully_used_pack_after_retention(client):
    http, backend_app = client
    tokens = _register_volume_pack(backend_app, session_id="s-spent-pack")
    entry = backend_app.paper_tokens_dict["s-spent-pack"]
    entry["expires_at"] = 0
    entry["created_at"] = time.time() - (backend_app.PACK_SPENT_RETENTION_DAYS + 1) * 86400
    entry["consumed_tokens"] = list(tokens)
    backend_app.paper_tokens_dict["s-spent-pack"] = entry
    for tok in tokens:
        backend_app.paper_token_index_dict[tok] = "s-spent-pack"

    backend_app.sweep_expired_paper_tokens()

    assert backend_app.paper_tokens_dict.get("s-spent-pack") is None
    for tok in tokens:
        assert backend_app.paper_token_index_dict.get(tok) is None


def test_sweep_keeps_recently_spent_pack(client):
    http, backend_app = client
    tokens = _register_volume_pack(backend_app, session_id="s-recent-spent")
    entry = backend_app.paper_tokens_dict["s-recent-spent"]
    entry["expires_at"] = 0
    entry["consumed_tokens"] = list(tokens)
    backend_app.paper_tokens_dict["s-recent-spent"] = entry

    backend_app.sweep_expired_paper_tokens()

    assert backend_app.paper_tokens_dict.get("s-recent-spent") is not None


def test_winback_skipped_when_buyer_purchased_again(client):
    """Privacy policy: the win-back email goes out 'only if you haven't
    purchased again'. The earlier purchase of a repeat buyer is superseded;
    the latest purchase, and one-time buyers, are not."""
    _http, backend_app = client
    entries = [
        ("s-first", {"email": "Repeat@Example.com", "purchased_at": 1000}),
        ("s-second", {"email": "repeat@example.com", "purchased_at": 5000}),
        ("s-once", {"email": "once@example.com", "purchased_at": 1000}),
        ("s-noemail", {"email": "", "purchased_at": 1000}),
    ]
    assert backend_app._sessions_with_later_purchase(entries) == {"s-first"}


def test_anonymity_report_uses_readable_category_headings(client):
    _http, backend_app = client
    md = backend_app._format_anonymity_md({"leaks": [
        {"category": "irb_number", "severity": "major", "where": "Methods", "quote": "Protocol 2024-117", "fix": "Replace with [IRB protocol]."},
        {"category": "email_or_url", "severity": "critical", "where": "Data availability", "quote": "github.com/x", "fix": "Use an anonymized link."},
        {"category": "something_new", "severity": "minor", "where": "Intro", "quote": "q", "fix": "f"},
    ]})
    assert "## IRB and ethics protocol numbers" in md
    assert "## Emails and URLs" in md
    assert "## Something new" in md
    assert "Irb Number" not in md and "Email Or Url" not in md


# ---------------------------------------------------------------------------
# ModernTex follow-up emails: /lifecycle/register and product-aware stages
# ---------------------------------------------------------------------------

def test_lifecycle_register_requires_webhook_secret(client, monkeypatch):
    http, _backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    r = http.post(
        "/lifecycle/register",
        json={"session_id": "m1", "email": "a@b.com", "product": "moderntex"},
        headers={"x-webhook-secret": "wrong"},
    )
    assert r.status_code == 401


def test_lifecycle_register_seeds_moderntex_once(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    headers = {"x-webhook-secret": "correct-secret"}
    payload = {"session_id": "m1", "email": "a@b.com", "product": "moderntex"}
    r1 = http.post("/lifecycle/register", json=payload, headers=headers)
    assert r1.status_code == 200 and r1.json()["status"] == "registered"
    entry = backend_app.customer_lifecycle_dict.get("m1")
    assert entry["product"] == "moderntex" and entry["last_stage_sent"] is None
    r2 = http.post("/lifecycle/register", json=payload, headers=headers)
    assert r2.json()["status"] == "exists"


def test_lifecycle_register_respects_optout_and_rejects_other_products(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    headers = {"x-webhook-secret": "correct-secret"}
    backend_app.lifecycle_optout_dict["gone@b.com"] = True
    r = http.post("/lifecycle/register", json={"session_id": "m2", "email": "gone@b.com", "product": "moderntex"}, headers=headers)
    assert r.json()["status"] == "opted_out"
    assert backend_app.customer_lifecycle_dict.get("m2") is None
    for product in ("paper-review", "kit-bundle", ""):
        r = http.post("/lifecycle/register", json={"session_id": "m3", "email": "a@b.com", "product": product}, headers=headers)
        assert r.status_code == 400
    r = http.post("/lifecycle/register", json={"session_id": "m4", "email": "", "product": "moderntex"}, headers=headers)
    assert r.status_code == 400


def test_lifecycle_next_stage_by_product(client):
    _http, backend_app = client
    day = 86400
    nxt = backend_app._lifecycle_next_stage
    mtx = {"product": "moderntex", "purchased_at": 0, "last_stage_sent": None}
    assert nxt(mtx, 2 * day) is None
    assert nxt(mtx, 3 * day)[0] == "mtx_tips"
    assert nxt({**mtx, "last_stage_sent": "mtx_tips"}, 20 * day) is None
    assert nxt({**mtx, "last_stage_sent": "mtx_tips"}, 21 * day)[0] == "mtx_before_submit"
    assert nxt({**mtx, "last_stage_sent": "mtx_before_submit"}, 400 * day) is None
    # Entries from before the product field existed are Paper Review.
    legacy = {"purchased_at": 0, "last_stage_sent": None}
    assert nxt(legacy, 3 * day)[0] == "tips"
    assert nxt({**legacy, "last_stage_sent": "review_request"}, 90 * day)[0] == "winback"
    assert nxt({**legacy, "last_stage_sent": "winback"}, 400 * day) is None
    # Unknown products and stages are skipped, not crashed on.
    assert nxt({"product": "nope", "purchased_at": 0, "last_stage_sent": None}, 99 * day) is None
    assert nxt({"purchased_at": 0, "last_stage_sent": "mtx_tips"}, 99 * day) is None
    for stage, _days, fn in backend_app.MTX_LIFECYCLE_STAGES:
        assert stage in backend_app.LIFECYCLE_SUBJECTS


def test_moderntex_lifecycle_templates_name_the_product():
    from latextools import delivery
    for fn in (delivery.html_lifecycle_mtx_tips, delivery.html_lifecycle_mtx_before_submit):
        html = fn(unsubscribe_url="https://example.test/u")
        assert "because you bought ModernTex" in html
        assert "https://example.test/u" in html
        assert "Paper Review." not in html.split("<hr")[-1]
    assert "because you bought a Paper Review" in delivery.html_lifecycle_winback(unsubscribe_url="u")


# ---------------------------------------------------------------------------
# ModernTex trial emails: /lifecycle/trial
# ---------------------------------------------------------------------------

def _no_send(monkeypatch):
    from latextools import delivery
    sent = []

    async def fake_send(client, **kw):
        sent.append(kw)
        return {"status": "ok"}
    monkeypatch.setattr(delivery, "send_email", fake_send)
    return sent


def test_trial_signup_sends_setup_and_seeds_sequence(client, monkeypatch):
    http, backend_app = client
    sent = _no_send(monkeypatch)
    r = http.post("/lifecycle/trial", json={"email": "Trial@Example.com"})
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    entry = backend_app.customer_lifecycle_dict.get("trial:trial@example.com")
    assert entry["product"] == "moderntex-trial"
    assert entry["last_stage_sent"] == "trial_setup"
    assert len(sent) == 1 and sent[0]["to"] == "Trial@Example.com"
    # A second request neither re-sends nor resets the sequence.
    http.post("/lifecycle/trial", json={"email": "trial@example.com"})
    assert len(sent) == 1
    nxt = backend_app._lifecycle_next_stage
    assert nxt(entry, entry["purchased_at"] + 4 * 86400)[0] == "trial_features"


def test_trial_signup_is_silent_for_honeypot_optout_and_buyers(client, monkeypatch):
    http, backend_app = client
    sent = _no_send(monkeypatch)
    assert http.post("/lifecycle/trial", json={"email": "bot@example.com", "website": "x"}).json() == {"status": "ok"}
    backend_app.lifecycle_optout_dict["out@example.com"] = True
    assert http.post("/lifecycle/trial", json={"email": "out@example.com"}).json() == {"status": "ok"}
    backend_app.customer_lifecycle_dict["cs_1"] = {"email": "owner@example.com", "product": "moderntex", "purchased_at": 1}
    assert http.post("/lifecycle/trial", json={"email": "OWNER@example.com"}).json() == {"status": "ok"}
    assert sent == []
    assert backend_app.customer_lifecycle_dict.get("trial:bot@example.com") is None
    assert http.post("/lifecycle/trial", json={"email": "not-an-email"}).status_code == 400


def test_buying_moderntex_closes_the_trial_sequence(client, monkeypatch):
    http, backend_app = client
    _no_send(monkeypatch)
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    http.post("/lifecycle/trial", json={"email": "t@example.com"})
    r = http.post("/lifecycle/register", json={"session_id": "cs_9", "email": "t@example.com", "product": "moderntex"},
                  headers={"x-webhook-secret": "s"})
    assert r.json()["status"] == "registered"
    trial = backend_app.customer_lifecycle_dict.get("trial:t@example.com")
    assert trial["last_stage_sent"] == "trial_ending" and trial.get("converted_at")
    assert backend_app._lifecycle_next_stage(trial, trial["purchased_at"] + 30 * 86400) is None
    # The trial webhook path cannot be used to register a trial.
    r = http.post("/lifecycle/register", json={"session_id": "x", "email": "t@example.com", "product": "moderntex-trial"},
                  headers={"x-webhook-secret": "s"})
    assert r.status_code == 400


def test_trial_signups_do_not_count_as_purchases_for_winback(client):
    _http, backend_app = client
    entries = [
        ("s-review", {"email": "a@example.com", "purchased_at": 1000}),
        ("trial:a@example.com", {"email": "a@example.com", "product": "moderntex-trial", "purchased_at": 5000}),
    ]
    assert backend_app._sessions_with_later_purchase(entries) == set()


# ---------------------------------------------------------------------------
# Paper Review decision-date reminder (upload page, optional)
# ---------------------------------------------------------------------------

def test_submit_with_remind_weeks_schedules_one_reminder(client):
    http, backend_app = client
    token = _register(backend_app, session_id="sess-rem")
    backend_app.customer_lifecycle_dict["sess-rem"] = {"email": "buyer@example.com", "purchased_at": time.time(), "last_stage_sent": None}
    before = time.time()
    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general", "remind_weeks": "8"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 200, r.text
    reminders = backend_app.customer_lifecycle_dict.get("sess-rem")["decision_reminders"]
    assert len(reminders) == 1
    assert before + 8 * 7 * 86400 - 5 <= reminders[0] <= time.time() + 8 * 7 * 86400 + 5


def test_submit_ignores_unknown_remind_values(client):
    http, backend_app = client
    token = _register(backend_app, session_id="sess-rem2")
    backend_app.customer_lifecycle_dict["sess-rem2"] = {"email": "buyer@example.com", "purchased_at": time.time(), "last_stage_sent": None}
    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general", "remind_weeks": "999"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r.status_code == 200
    assert "decision_reminders" not in backend_app.customer_lifecycle_dict.get("sess-rem2")


def test_schedule_decision_reminder_caps_and_skips_missing_entries(client):
    _http, backend_app = client
    assert backend_app._schedule_decision_reminder("nope", 4) is False
    backend_app.customer_lifecycle_dict["pack"] = {"email": "lab@example.com", "purchased_at": 0}
    for i in range(25):
        backend_app._schedule_decision_reminder("pack", 4, now=i)
    assert len(backend_app.customer_lifecycle_dict.get("pack")["decision_reminders"]) == backend_app.MAX_DECISION_REMINDERS


def test_decision_reminder_template():
    from latextools import delivery
    html = delivery.html_lifecycle_decision_reminder(manuscript_title="<b>My paper</b>", unsubscribe_url="https://x/u")
    assert "&lt;b&gt;My paper&lt;/b&gt;" in html and "Response to Reviewers ($12)" in html and "https://x/u" in html


def test_sweep_sends_due_decision_reminder_once(client, monkeypatch):
    _http, backend_app = client
    sent = _no_send(monkeypatch)
    now = time.time()
    backend_app.customer_lifecycle_dict["s-dr"] = {
        "email": "author@example.com", "purchased_at": now - 60 * 86400,
        "last_stage_sent": "review_request", "manuscript_title": "T",
        "decision_reminders": [now - 10, now + 86400],
    }
    out = backend_app.lifecycle_email_sweep.local()
    assert out.get("decision_reminder") == 1
    assert [m["subject"] for m in sent] == ["When the reviews come back"]
    assert backend_app.customer_lifecycle_dict.get("s-dr")["decision_reminders"] == [now + 86400]
    backend_app.lifecycle_email_sweep.local()
    assert len(sent) == 1


def test_ready_email_names_the_product_and_offers_one_next_step():
    from latextools import delivery
    pr = delivery.html_review_ready(status_url="https://x/s", manuscript_title="<i>T</i>", amount_cents=900)
    assert "Your Paper Review is ready" in pr and "&lt;i&gt;T&lt;/i&gt;" in pr and "Citation Gap" in pr
    cl = delivery.html_review_ready(status_url="https://x/s", amount_cents=200, product="cover-letter")
    assert "Your cover letter checklist is ready" in cl and "Paper Review is ready" not in cl and "$2" in cl
    rr = delivery.html_review_ready(status_url="https://x/s", amount_cents=500, product="resume-review")
    assert "Your Resume Review is ready" in rr and "utm_campaign=ready" not in rr
    for key in ("cover-letter", "anonymity-check", "citation-gap", "revision-review", "response-review", "resume-review"):
        assert key in delivery._READY_NAMES


def test_lifecycle_stats_counts_without_addresses(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    d = backend_app.customer_lifecycle_dict
    d["a"] = {"email": "x@e.com", "last_stage_sent": "tips", "decision_reminders": [1, 2]}
    d["trial:y@e.com"] = {"email": "y@e.com", "product": "moderntex-trial", "last_stage_sent": "trial_ending", "converted_at": 5}
    d["trial:z@e.com"] = {"email": "z@e.com", "product": "moderntex-trial", "last_stage_sent": "trial_setup"}
    d["m"] = {"email": "m@e.com", "product": "moderntex", "last_stage_sent": None}
    backend_app.lifecycle_optout_dict["gone@e.com"] = True
    assert http.get("/lifecycle/stats", headers={"x-webhook-secret": "no"}).status_code == 401
    body = http.get("/lifecycle/stats", headers={"x-webhook-secret": "s"}).json()
    assert body["moderntex_trial"] == {"signups": 2, "bought": 1}
    assert body["entries_by_product"] == {"paper-review": 1, "moderntex-trial": 2, "moderntex": 1}
    assert body["decision_reminders_waiting"] == 2 and body["unsubscribed"] == 1
    assert "@" not in str(body)


def test_unsubscribe_works_for_capitalised_addresses_and_old_links(client, monkeypatch):
    import hashlib, hmac
    http, backend_app = client
    monkeypatch.setenv("SUBSCRIBE_SECRET", "sek")
    new_token = hmac.new(b"sek", b"lifecycle:jane.doe@uni.edu", hashlib.sha256).hexdigest()
    r = http.get("/paper-review/lifecycle/unsubscribe", params={"email": "jane.doe@uni.edu", "token": new_token})
    assert r.status_code == 200
    assert backend_app.lifecycle_optout_dict.get("jane.doe@uni.edu") is True
    # A link sent before normalisation was signed over the address as stored.
    old_token = hmac.new(b"sek", b"lifecycle:Bob.Roe@Uni.edu", hashlib.sha256).hexdigest()
    r = http.get("/paper-review/lifecycle/unsubscribe", params={"email": "Bob.Roe@Uni.edu", "token": old_token})
    assert r.status_code == 200
    assert backend_app.lifecycle_optout_dict.get("bob.roe@uni.edu") is True
    assert http.get("/paper-review/lifecycle/unsubscribe", params={"email": "x@y.com", "token": "bad"}).status_code == 400
    # The opt-out is honoured whatever case the address arrives in later.
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    r = http.post("/lifecycle/register", json={"session_id": "cs_b", "email": "BOB.ROE@uni.edu", "product": "moderntex"},
                  headers={"x-webhook-secret": "s"})
    assert r.json()["status"] == "opted_out"


def test_small_tool_purchase_gets_no_paper_review_follow_ups(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    h = {"x-webhook-secret": "s"}
    for sid, prod in (("s-cl", "cover-letter"), ("s-pr", "paper-review-standard")):
        r = http.post("/paper-review/register-token", headers=h, json={
            "session_id": sid, "product": prod, "email": "a@b.com",
            "amount_paid": backend_app.PAID_PRODUCTS[prod]["amount"]})
        assert r.status_code == 200, r.text
    assert backend_app.customer_lifecycle_dict.get("s-cl") is None
    assert backend_app.customer_lifecycle_dict.get("s-pr") is not None


def test_pack_tokens_include_the_anonymity_scan(client):
    _http, backend_app = client
    for key in ("paper-review-pack-5", "paper-review-pack-20"):
        assert backend_app.PAID_PRODUCTS[key].get("bundled_anonymity") is True


def test_emails_reply_to_ben_and_can_change_sender_name(monkeypatch):
    import asyncio, json
    from latextools import delivery
    monkeypatch.setenv("RESEND_API_KEY", "re_x")
    seen = []

    class Resp:
        status_code = 200
        text = "{}"
        def json(self): return {"id": "1"}

    class Client:
        async def post(self, url, json=None, headers=None, **kw):
            seen.append(json); return Resp()

    asyncio.run(delivery.send_email(Client(), to="a@b.com", subject="s", html="h", from_name="Purplelink"))
    asyncio.run(delivery.send_email(Client(), to="a@b.com", subject="s", html="h"))
    assert seen[0]["from"] == "Purplelink <reviews@purplelink.llc>"
    assert seen[1]["from"] == delivery.FROM_ADDRESS
    assert all(b["reply_to"] == "ben@purplelink.llc" for b in seen)


def test_sweep_deletes_finished_and_unsubscribed_entries(client, monkeypatch):
    _http, backend_app = client
    _no_send(monkeypatch)
    now = time.time()
    d = backend_app.customer_lifecycle_dict
    d["done"] = {"email": "a@e.com", "purchased_at": now - 200 * 86400, "last_stage_sent": "winback", "last_sent_at": now - 40 * 86400}
    d["recent"] = {"email": "b@e.com", "purchased_at": now - 95 * 86400, "last_stage_sent": "winback", "last_sent_at": now - 5 * 86400}
    d["waiting"] = {"email": "c@e.com", "purchased_at": now - 200 * 86400, "last_stage_sent": "winback", "last_sent_at": now - 40 * 86400, "decision_reminders": [now + 86400]}
    d["trial-converted"] = {"email": "d@e.com", "product": "moderntex-trial", "purchased_at": now - 60 * 86400, "last_stage_sent": "trial_ending", "converted_at": now - 50 * 86400}
    d["gone"] = {"email": "Gone@E.com", "purchased_at": now, "last_stage_sent": None}
    backend_app.lifecycle_optout_dict["gone@e.com"] = True
    backend_app.lifecycle_email_sweep.local()
    assert d.get("done") is None and d.get("trial-converted") is None and d.get("gone") is None
    assert d.get("recent") is not None and d.get("waiting") is not None


def test_single_purchase_emails_a_link_to_start(client, monkeypatch):
    http, backend_app = client
    sent = _no_send(monkeypatch)
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    h = {"x-webhook-secret": "s"}
    r = http.post("/paper-review/register-token", headers=h, json={
        "session_id": "cs_pr", "product": "paper-review-standard", "email": "a@b.com", "amount_paid": 900})
    tok = r.json()["tokens"][0]
    r = http.post("/paper-review/register-token", headers=h, json={
        "session_id": "cs_cl", "product": "cover-letter", "email": "a@b.com", "amount_paid": 200})
    links = [m for m in sent if "link to start" in m["subject"]]
    assert len(links) == 2
    assert f"/tools/paper-review/upload/?direct_token={tok}" in links[0]["html"]
    assert "/tools/cover-letter/compose/?session_id=cs_cl" in links[1]["html"]


# ---------------------------------------------------------------------------
# Submission-deadline reminder (free checklist, optional)
# ---------------------------------------------------------------------------

def _iso_days_ahead(days):
    import datetime as _dt
    return (_dt.datetime.now(_dt.timezone.utc).date() + _dt.timedelta(days=days)).isoformat()


def test_deadline_signup_schedules_one_email_a_week_ahead(client, monkeypatch):
    http, backend_app = client
    sent = _no_send(monkeypatch)
    r = http.post("/lifecycle/deadline", json={"email": "Author@Example.com", "deadline": _iso_days_ahead(30), "venue": "  NeurIPS\n2026 "})
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert sent == []  # nothing goes out at sign-up
    entry = backend_app.customer_lifecycle_dict.get("deadline:author@example.com")
    assert entry["product"] == "deadline-reminder" and entry["venue"] == "NeurIPS 2026"
    assert entry["deadline"] == _iso_days_ahead(30)
    nxt = backend_app._lifecycle_next_stage
    assert nxt(entry, time.time()) is None
    assert nxt(entry, entry["purchased_at"] + 1)[0] == "deadline_week"
    # A second sign-up replaces the first rather than adding another.
    http.post("/lifecycle/deadline", json={"email": "author@example.com", "deadline": _iso_days_ahead(60)})
    entry2 = backend_app.customer_lifecycle_dict.get("deadline:author@example.com")
    assert entry2["deadline"] == _iso_days_ahead(60) and entry2["venue"] == ""


def test_deadline_signup_validates_and_is_silent_for_honeypot_and_optout(client, monkeypatch):
    http, backend_app = client
    _no_send(monkeypatch)
    assert http.post("/lifecycle/deadline", json={"email": "a@example.com", "deadline": "not-a-date"}).status_code == 400
    assert http.post("/lifecycle/deadline", json={"email": "a@example.com", "deadline": _iso_days_ahead(1)}).status_code == 400
    assert http.post("/lifecycle/deadline", json={"email": "a@example.com", "deadline": _iso_days_ahead(400)}).status_code == 400
    assert http.post("/lifecycle/deadline", json={"email": "nope", "deadline": _iso_days_ahead(20)}).status_code == 400
    assert http.post("/lifecycle/deadline", json={"email": "bot@example.com", "deadline": _iso_days_ahead(20), "website": "x"}).json() == {"status": "ok"}
    backend_app.lifecycle_optout_dict["out@example.com"] = True
    assert http.post("/lifecycle/deadline", json={"email": "Out@example.com", "deadline": _iso_days_ahead(20)}).json() == {"status": "ok"}
    assert backend_app.customer_lifecycle_dict.get("deadline:bot@example.com") is None
    assert backend_app.customer_lifecycle_dict.get("deadline:out@example.com") is None


def test_close_deadline_sends_on_next_sweep_then_never_again(client, monkeypatch):
    http, backend_app = client
    sent = _no_send(monkeypatch)
    http.post("/lifecycle/deadline", json={"email": "soon@example.com", "deadline": _iso_days_ahead(4), "venue": "ICLR"})
    out = backend_app.lifecycle_email_sweep.local()
    assert out.get("deadline_week") == 1
    # Four days out at sign-up: the email counts the real days instead of saying a week is left.
    assert [m["subject"] for m in sent] == ["4 days before your submission deadline"]
    assert "ICLR" in sent[0]["html"] and "Review my paper" in sent[0]["html"]
    assert "4 days to go" in sent[0]["html"] and "A week to go" not in sent[0]["html"]
    backend_app.lifecycle_email_sweep.local()
    assert len(sent) == 1


def test_deadline_entries_are_not_purchases(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    r = http.post("/lifecycle/register", json={"session_id": "x", "email": "a@example.com", "product": "deadline-reminder"},
                  headers={"x-webhook-secret": "s"})
    assert r.status_code == 400
    entries = [
        ("s-review", {"email": "a@example.com", "purchased_at": 1000}),
        ("deadline:a@example.com", {"email": "a@example.com", "product": "deadline-reminder", "purchased_at": 5000}),
    ]
    assert backend_app._sessions_with_later_purchase(entries) == set()


def test_deadline_reminder_names_the_days_left(client):
    from latextools import delivery
    _http, app_mod = client
    now = 1_765_000_000.0  # 2025-12-06 UTC
    import datetime as _dt
    today = _dt.datetime.fromtimestamp(now, _dt.timezone.utc).date()
    entry = lambda d: {"deadline": (today + _dt.timedelta(days=d)).isoformat()}
    assert app_mod._deadline_days_left(entry(7), now) == 7
    assert app_mod._deadline_days_left({"deadline": ""}, now) is None
    subj = app_mod.LIFECYCLE_SUBJECTS["deadline_week"]
    assert app_mod._deadline_subject(subj, 7) == "A week before your submission deadline"
    assert app_mod._deadline_subject(subj, None) == subj
    assert app_mod._deadline_subject(subj, 3) == "3 days before your submission deadline"
    assert app_mod._deadline_subject(app_mod.LIFECYCLE_SUBJECTS["deadline_week_resubmission"], 1) == \
        "One day before your resubmission deadline"
    week = delivery.html_lifecycle_deadline_week(deadline="Friday 9 October", unsubscribe_url="u", days_left=7)
    assert "A week to go" in week and "one email a week ahead" in week
    soon = delivery.html_lifecycle_deadline_week(deadline="Friday 9 October", unsubscribe_url="u", days_left=2)
    assert "2 days to go" in soon and "one email before the deadline" in soon and "a week" not in soon.lower()
    resub = delivery.html_lifecycle_deadline_week(kind="resubmission", unsubscribe_url="u", days_left=5)
    assert "5 days to go" in resub and "A week to go" not in resub


def test_deadline_template_escapes_venue():
    from latextools import delivery
    html = delivery.html_lifecycle_deadline_week(venue="<i>X</i>", deadline="Friday 9 October", unsubscribe_url="https://x/u")
    assert "&lt;i&gt;X&lt;/i&gt;" in html and "Friday 9 October" in html and "https://x/u" in html


# ---------------------------------------------------------------------------
# One reminder for a single purchase that has not been used
# ---------------------------------------------------------------------------

def _single_purchase(backend_app, session_id, *, age_days, category="paper-review", **extra):
    now = time.time()
    entry = {
        "tokens": ["tok-" + session_id], "product_key": "x",
        "product_cfg": {"category": category, "qty": 1},
        "email": "buyer@example.com", "consumed_tokens": [],
        "created_at": now - age_days * 86400,
        "expires_at": now - age_days * 86400 + 7 * 86400,
    }
    entry.update(extra)
    backend_app.paper_tokens_dict[session_id] = entry
    return entry


def test_purchases_waiting_selects_only_unused_single_purchases_in_window(client):
    _http, backend_app = client
    now = time.time()
    rows = [
        ("due", {"email": "a@x.com", "consumed_tokens": [], "created_at": now - 3 * 86400, "expires_at": now + 4 * 86400}),
        ("too-new", {"email": "a@x.com", "consumed_tokens": [], "created_at": now - 86400, "expires_at": now + 6 * 86400}),
        ("used", {"email": "a@x.com", "consumed_tokens": ["t"], "created_at": now - 3 * 86400, "expires_at": now + 4 * 86400}),
        ("pack", {"email": "a@x.com", "consumed_tokens": [], "created_at": now - 3 * 86400, "expires_at": 0}),
        ("ending", {"email": "a@x.com", "consumed_tokens": [], "created_at": now - 6.6 * 86400, "expires_at": now + 0.4 * 86400}),
        ("done", {"email": "a@x.com", "consumed_tokens": [], "created_at": now - 3 * 86400, "expires_at": now + 4 * 86400, "waiting_reminded_at": now - 10}),
        ("no-email", {"email": "", "consumed_tokens": [], "created_at": now - 3 * 86400, "expires_at": now + 4 * 86400}),
    ]
    assert [sid for sid, _ in backend_app._purchases_waiting(rows, now)] == ["due"]


def test_sweep_sends_one_waiting_reminder_with_the_start_link(client, monkeypatch):
    _http, backend_app = client
    sent = _no_send(monkeypatch)
    _single_purchase(backend_app, "cs_wait", age_days=3)
    _single_purchase(backend_app, "cs_cover", age_days=3, category="cover-letter", email="other@example.com")
    out = backend_app.lifecycle_email_sweep.local()
    assert out.get("purchase_waiting") == 2
    subjects = sorted(m["subject"] for m in sent)
    assert subjects == ["Your Paper Review is still waiting", "Your cover letter checklist is still waiting"]
    by_to = {m["to"]: m["html"] for m in sent}
    assert "direct_token=tok-cs_wait" in by_to["buyer@example.com"]
    assert "/tools/cover-letter/compose/?session_id=cs_cover" in by_to["other@example.com"]
    backend_app.lifecycle_email_sweep.local()
    assert len(sent) == 2  # never twice


def test_waiting_reminder_respects_optout(client, monkeypatch):
    _http, backend_app = client
    sent = _no_send(monkeypatch)
    _single_purchase(backend_app, "cs_out", age_days=3, email="Out@Example.com")
    backend_app.lifecycle_optout_dict["out@example.com"] = True
    backend_app.lifecycle_email_sweep.local()
    assert sent == []


# ---------------------------------------------------------------------------
# Feedback page
# ---------------------------------------------------------------------------

def test_feedback_rating_then_comment_updates_one_entry(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("SUBSCRIBE_SECRET", "sek")
    sig = backend_app._feedback_signature("cs_fb")
    r = http.post("/feedback", json={"rating": "useful", "product": "paper-review", "s": "cs_fb", "k": sig})
    assert r.status_code == 200
    fid = r.json()["id"]
    entry = backend_app.feedback_dict.get(fid)
    assert entry["rating"] == "useful" and entry["verified"] is True and entry["comment"] == ""
    r = http.post("/feedback", json={"id": fid, "rating": "partly", "product": "moderntex",
                                     "comment": "  Caught the power issue.  ", "quote_ok": True,
                                     "name": "Ana\n", "field": "Psychology"})
    assert r.json()["id"] == fid
    entry = backend_app.feedback_dict.get(fid)
    assert entry["rating"] == "partly" and entry["product"] == "paper-review"  # product fixed at first call
    assert entry["comment"] == "Caught the power issue." and entry["quote_ok"] is True and entry["name"] == "Ana"
    assert "email" not in entry and "s" not in entry


def test_feedback_rejects_bad_rating_and_marks_forged_links_unverified(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("SUBSCRIBE_SECRET", "sek")
    assert http.post("/feedback", json={"rating": "great"}).status_code == 400
    r = http.post("/feedback", json={"rating": "not_useful", "product": "nope", "s": "cs_x", "k": "0" * 32})
    entry = backend_app.feedback_dict.get(r.json()["id"])
    assert entry["verified"] is False and entry["product"] == "other"
    assert http.post("/feedback", json={"rating": "useful", "website": "bot"}).json() == {"status": "ok", "id": ""}
    # Quote permission without a comment means nothing to quote.
    r = http.post("/feedback", json={"rating": "useful", "quote_ok": True})
    assert backend_app.feedback_dict.get(r.json()["id"])["quote_ok"] is False


def test_feedback_summary_and_owner_endpoints(client, monkeypatch):
    http, backend_app = client
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "s")
    http.post("/feedback", json={"rating": "useful", "product": "paper-review", "comment": "Good"})
    http.post("/feedback", json={"rating": "not_useful", "product": "paper-review"})
    assert http.get("/feedback/list").status_code == 401
    rows = http.get("/feedback/list", headers={"x-webhook-secret": "s"}).json()["feedback"]
    assert len(rows) == 2
    stats = http.get("/lifecycle/stats", headers={"x-webhook-secret": "s"}).json()
    assert stats["feedback"]["counts"]["paper-review"] == {"useful": 1, "partly": 0, "not_useful": 1}
    assert [c["comment"] for c in stats["feedback"]["recent_comments"]] == ["Good"]


def test_review_request_email_carries_signed_rating_links(client, monkeypatch):
    _http, backend_app = client
    monkeypatch.setenv("SUBSCRIBE_SECRET", "sek")
    sent = _no_send(monkeypatch)
    backend_app.customer_lifecycle_dict["cs_rr"] = {
        "email": "a@example.com", "purchased_at": time.time() - 15 * 86400,
        "last_stage_sent": "tips", "manuscript_title": "T",
    }
    backend_app.lifecycle_email_sweep.local()
    html = [m["html"] for m in sent if m["subject"] == "How did the review hold up?"][0]
    sig = backend_app._feedback_signature("cs_rr")
    assert "feedback/?p=paper-review&amp;s=cs_rr&amp;k=%s&amp;r=useful" % sig in html


def test_resubmission_deadline_gets_its_own_email(client, monkeypatch):
    http, backend_app = client
    sent = _no_send(monkeypatch)
    http.post("/lifecycle/deadline", json={"email": "rr@example.com", "deadline": _iso_days_ahead(5), "venue": "JAMA", "kind": "resubmission"})
    assert backend_app.customer_lifecycle_dict.get("deadline:rr@example.com")["kind"] == "resubmission"
    backend_app.lifecycle_email_sweep.local()
    assert [m["subject"] for m in sent] == ["5 days before your resubmission deadline"]
    assert "revision for JAMA" in sent[0]["html"] and "Check my response letter" in sent[0]["html"]
    # An unknown kind falls back to a first submission.
    http.post("/lifecycle/deadline", json={"email": "x@example.com", "deadline": _iso_days_ahead(30), "kind": "grant"})
    assert backend_app.customer_lifecycle_dict.get("deadline:x@example.com")["kind"] == "submission"


def test_a_rejected_upload_does_not_burn_the_token(client):
    """A customer who picks the wrong file must be able to retry with the right
    one: the claim taken before validation has to be released on every rejection."""
    http, backend_app = client
    token = _register(backend_app, session_id="s-retry-after-reject")

    r = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(b"not a pdf at all"), "application/pdf")},
    )
    assert r.status_code == 400
    assert backend_app.paper_token_claims_dict.get(token) is None

    r2 = http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")},
    )
    assert r2.status_code == 200, r2.text


# ---- Word (.docx) uploads ---------------------------------------------------------------

def _docx_post(http, token, name="paper.docx", body=b"PK\x03\x04docx"):
    return http.post(
        "/paper-review/submit",
        data={"token": token, "domain": "general"},
        files={"file": (name, io.BytesIO(body), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )


def test_a_word_upload_is_converted_and_the_review_runs_on_the_pdf(client, monkeypatch):
    from latextools import docx_to_pdf as d2p
    http, backend_app = client
    token = _register(backend_app, session_id="s-docx-ok")
    monkeypatch.setattr(d2p, "convert", lambda data: d2p.Conversion(pdf=PDF_BYTES, images_dropped=False))

    r = _docx_post(http, token)
    assert r.status_code == 200, r.text
    args, kwargs = backend_app.paper_review_pipeline.calls[0]
    assert args[1] == PDF_BYTES                       # the converted PDF, not the .docx
    assert kwargs["source_note"] == d2p.NOTE_CONVERTED
    assert token in backend_app.paper_tokens_dict["s-docx-ok"]["consumed_tokens"]


def test_dropped_images_are_mentioned_in_the_note(client, monkeypatch):
    from latextools import docx_to_pdf as d2p
    http, backend_app = client
    token = _register(backend_app, session_id="s-docx-img")
    monkeypatch.setattr(d2p, "convert", lambda data: d2p.Conversion(pdf=PDF_BYTES, images_dropped=True))
    assert _docx_post(http, token).status_code == 200
    assert "left out" in backend_app.paper_review_pipeline.calls[0][1]["source_note"]


def test_a_pdf_upload_carries_no_conversion_note(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-pdf-note")
    r = http.post("/paper-review/submit", data={"token": token, "domain": "general"},
                  files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")})
    assert r.status_code == 200
    assert backend_app.paper_review_pipeline.calls[0][1]["source_note"] == ""


def test_a_failed_conversion_is_explained_and_does_not_burn_the_token(client, monkeypatch):
    from latextools import docx_to_pdf as d2p
    http, backend_app = client
    token = _register(backend_app, session_id="s-docx-fail")

    def boom(data):
        raise d2p.DocxError("That Word file is password-protected. Save an unprotected copy and upload that.")

    monkeypatch.setattr(d2p, "convert", boom)
    r = _docx_post(http, token)
    assert r.status_code == 422 and r.json()["error"] == "convert"
    assert "password-protected" in r.json()["detail"]
    assert backend_app.paper_review_pipeline.calls == []
    assert backend_app.paper_token_claims_dict.get(token) is None
    assert token not in (backend_app.paper_tokens_dict["s-docx-fail"].get("consumed_tokens") or [])

    # The same token still works with the PDF the author exports afterwards.
    r2 = http.post("/paper-review/submit", data={"token": token, "domain": "general"},
                   files={"file": ("paper.pdf", io.BytesIO(PDF_BYTES), "application/pdf")})
    assert r2.status_code == 200, r2.text


def test_an_unexpected_conversion_crash_is_a_422_with_advice_not_a_500(client, monkeypatch):
    from latextools import docx_to_pdf as d2p
    http, backend_app = client
    token = _register(backend_app, session_id="s-docx-crash")

    def crash(data):
        raise RuntimeError("secret manuscript text")

    monkeypatch.setattr(d2p, "convert", crash)
    r = _docx_post(http, token)
    assert r.status_code == 422
    assert "secret manuscript text" not in r.text and "Export it to PDF" in r.json()["detail"]
    assert backend_app.paper_token_claims_dict.get(token) is None


def test_a_pdf_renamed_to_docx_is_refused_by_the_real_inspection(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-docx-fake")
    r = _docx_post(http, token, body=PDF_BYTES)
    assert r.status_code == 422 and "not a Word" in r.json()["detail"]
    assert backend_app.paper_token_claims_dict.get(token) is None


def test_other_extensions_are_still_refused_and_name_both_formats(client):
    http, backend_app = client
    token = _register(backend_app, session_id="s-txt")
    r = _docx_post(http, token, name="paper.txt", body=b"hello")
    assert r.status_code == 400 and ".pdf or .docx" in r.json()["detail"]
    assert backend_app.paper_token_claims_dict.get(token) is None


def test_the_source_note_goes_under_the_report_title():
    import app as backend_app
    note = "_Note: converted._"
    md = "# Manuscript Review\n\n## What's Working\n- x\n"
    out = backend_app._prepend_source_note(md, note)
    assert out.startswith("# Manuscript Review\n\n_Note: converted._\n\n## What's Working")
    assert backend_app._prepend_source_note("no title here\n", note).startswith(note + "\n\nno title here")
    assert backend_app._prepend_source_note("# Only a title", note) == "# Only a title\n\n_Note: converted._\n"


def test_the_modertex_before_you_submit_email_points_at_the_free_preview_and_says_what_it_does():
    from latextools import delivery
    html = delivery.html_lifecycle_mtx_before_submit(unsubscribe_url="https://example.invalid/u")
    assert "tools/paper-review/?utm_source=email&amp;utm_campaign=mtx-d21#pr-preview-h" in html
    assert "retracted" in html and "Word file" in html
    assert "within about a day" in html               # the retention wording matches the product page
    assert "four AI reviewers" not in html


def test_deadline_reminder_on_the_day_says_today(client):
    from latextools import delivery
    _http, app_mod = client
    subj = app_mod.LIFECYCLE_SUBJECTS["deadline_week"]
    assert app_mod._deadline_subject(subj, 0) == "Today: your submission deadline"
    assert app_mod._deadline_subject(subj, 1) == "One day before your submission deadline"
    today = delivery.html_lifecycle_deadline_week(deadline="Friday 9 October", unsubscribe_url="u", days_left=0)
    assert "Deadline today" in today and "to go" not in today and "a week" not in today.lower()


def test_a_late_sweep_after_the_deadline_sends_nothing(client, monkeypatch):
    import time
    http, backend_app = client
    sent = _no_send(monkeypatch)
    http.post("/lifecycle/deadline", json={"email": "late@example.com", "deadline": _iso_days_ahead(4), "venue": "ICLR"})
    real = time.time()
    monkeypatch.setattr(time, "time", lambda: real + 6 * 86400)  # the sweep runs two days after the deadline
    out = backend_app.lifecycle_email_sweep.local()
    assert sent == [] and not out.get("deadline_week")
    out = backend_app.lifecycle_email_sweep.local()
    assert sent == []  # marked as handled, not retried


# ---- multi-review orders: one link reaches only its own review ------------------------------------------------

def _pack(http, backend_app, monkeypatch, product="paper-review-pack-5", session_id="cs_pack5"):
    monkeypatch.setenv("BACKEND_WEBHOOK_SECRET", "correct-secret")
    monkeypatch.setenv("SUBSCRIBE_SECRET", "test-secret")
    r = http.post("/paper-review/register-token", headers={"x-webhook-secret": "correct-secret"}, json={
        "session_id": session_id, "product": product, "email": "",
        "amount_paid": backend_app.PAID_PRODUCTS[product]["amount"]})
    assert r.status_code == 200, r.text
    return r.json()["tokens"]


@pytest.mark.parametrize("product", ["paper-review-pack-5", "paper-review-pack-20"])
def test_pack_link_redeems_submits_and_reports_only_its_own_review(client, monkeypatch, product):
    http, backend_app = client
    tokens = _pack(http, backend_app, monkeypatch, product)
    mine = tokens[3]

    got = http.post("/paper-review/redeem-session", json={"token": mine}).json()
    assert (got["token"], got["tokens"], got["unused_tokens"]) == (mine, [mine], [mine])
    assert "cs_pack5" not in str(got) and not any(t in str(got) for t in tokens if t != mine)

    r = http.post("/paper-review/submit", data={"token": got["token"]},
                  files={"file": ("p.pdf", io.BytesIO(PDF_BYTES), "application/pdf")})
    assert r.status_code == 200, r.text
    assert backend_app.paper_tokens_dict["cs_pack5"]["consumed_tokens"] == [mine]

    used = http.post("/paper-review/redeem-session", json={"token": mine})
    assert used.status_code == 409 and used.json()["status_url"].endswith("?token=" + mine)

    backend_app.paper_jobs_dict[mine] = {"status": "done", "result_md": "# report"}
    done = http.get("/paper-review/status", params={"token": mine}).json()
    assert done["status"] == "done" and "session_id" not in done and "cs_pack5" not in str(done)

    # The buyer's session id still shows the whole pack.
    buyer = http.post("/paper-review/redeem-session", json={"session_id": "cs_pack5"}).json()
    assert buyer["tokens"] == tokens and buyer["unused_tokens"] == [t for t in tokens if t != mine]


def test_publication_pack_token_never_reports_the_order_session(client, monkeypatch):
    http, backend_app = client
    _pack(http, backend_app, monkeypatch, "publication-pack", "cs_pub")
    for key in ("cs_pub", "cs_pub#revision", "cs_pub#draft"):
        token = backend_app.paper_tokens_dict[key]["tokens"][0]
        backend_app.paper_jobs_dict[token] = {"status": "done", "result_md": "# report"}
        assert "cs_pub" not in http.get("/paper-review/status", params={"token": token}).text
        backend_app.paper_jobs_dict[token] = {"status": "error", "replacement_token": token}
        assert "cs_pub" not in http.get("/paper-review/status", params={"token": token}).text
