"""/paper-review/invoice: the order was already paid through Checkout, so its invoice must end up paid, and an order has
one invoice however many times the button is pressed. Stripe is a small in-memory state machine; nothing leaves the test."""
import httpx
import pytest

from latextools import delivery
from test_app_paper_review_endpoints import client, _register  # noqa: F401

SESSION = "cs_paid_1"


class _Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.text = data, status, str(data)

    def json(self):
        return self._d


class FakeStripe:
    """Invoices move draft -> open -> paid, as on Stripe: finalizing spends the customer's credit, and an invoice with
    nothing left is then paid. `amount_due` is what the PDF prints; paying out of band does not lower it."""

    def __init__(self, amount=2400, payment_status="paid", customer="cus_1"):
        self.session = {"payment_status": payment_status, "customer": customer, "amount_total": amount,
                        "currency": "usd", "customer_details": {"email": "buyer@example.com"}}
        self.invoices, self.items, self.replay, self.posts, self.fail = {}, [], {}, [], set()
        self.credit = {}

    def _view(self, inv):
        total = sum(int(i["amount"]) for i in self.items if i["invoice"] == inv["id"])
        paid = inv["status"] == "paid"
        return _Resp({**inv, "total": total, "amount_due": total - inv.get("applied", 0),
                      "amount_remaining": 0 if paid else total - inv.get("applied", 0),
                      "lines": {"data": [i for i in self.items if i["invoice"] == inv["id"]]},
                      "invoice_pdf": f"https://stripe.test/{inv['id']}.pdf" if inv["status"] != "draft" else None,
                      "hosted_invoice_url": f"https://stripe.test/{inv['id']}" if inv["status"] != "draft" else None})

    async def get(self, url, **k):
        path = url.split("/v1/")[1]
        if path.startswith("checkout/sessions/"):
            return _Resp(self.session)
        inv = self.invoices.get(path.split("/")[1])
        return self._view(inv) if inv else _Resp({"error": "none"}, 404)

    async def post(self, url, data=None, headers=None, **k):
        path, data = url.split("/v1/")[1], data or {}
        self.posts.append((path, data))
        step = path.split("/")[-1]
        if step in self.fail:
            self.fail.discard(step)
            return _Resp({"error": "boom"}, 500)
        idem = (headers or {}).get("Idempotency-Key")
        if idem and idem in self.replay:
            return self.replay[idem]
        if path == "customers":
            self.credit[f"cus_{len(self.credit) + 100}"] = 0
            r = _Resp({"id": list(self.credit)[-1]})
        elif path.endswith("/balance_transactions"):
            self.credit[path.split("/")[1]] -= int(data["amount"])
            r = _Resp({"id": "cbtxn_1"})
        elif path == "invoices":
            inv = {"id": f"in_{len(self.invoices) + 1}", "status": "draft", "customer": data["customer"],
                   "footer": data["footer"]}
            self.invoices[inv["id"]] = inv
            r = self._view(inv)
        elif path == "invoiceitems":
            self.items.append(dict(data))
            r = _Resp({"id": "ii_1"})
        else:
            _, iid, action = path.split("/")
            inv = self.invoices[iid]
            if action == "finalize":
                assert inv["status"] == "draft"
                inv["status"] = "open"
                inv["applied"] = min(self._view(inv).json()["total"], self.credit[inv["customer"]])
                self.credit[inv["customer"]] -= inv["applied"]
                if not self._view(inv).json()["amount_due"]:
                    inv["status"] = "paid"
            elif action == "pay":
                if inv["status"] != "open":
                    return _Resp({"error": "Invoice is already paid"}, 400)
                assert data.get("paid_out_of_band") == "true", "must never charge the buyer again"
                inv["status"] = "paid"
            r = self._view(inv)
        if idem:
            self.replay[idem] = r
        return r

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


@pytest.fixture
def env(client, monkeypatch):  # noqa: F811
    http, app = client
    mails = []

    async def send(_c, **k):
        mails.append(k)
        return {"status": "ok"}

    monkeypatch.setitem(app.os.environ, "STRIPE_SECRET_KEY", "sk_test_fake")
    monkeypatch.setattr(delivery, "send_email", send)

    def setup(**kw):
        stripe = FakeStripe(**kw)
        monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: stripe)
        token = _register(app, session_id=SESSION)
        return stripe, lambda tax="": http.post(
            "/paper-review/invoice", json={"session_id": SESSION, "token": token, "tax_id_line": tax})

    return setup, app, mails


def test_invoice_for_a_paid_order_has_nothing_due(env):
    setup, _, mails = env
    stripe, ask = setup()
    r = ask()
    assert r.status_code == 200, r.text
    inv = stripe._view(stripe.invoices["in_1"]).json()
    assert (inv["status"], inv["total"], inv["amount_due"]) == ("paid", 2400, 0)
    # the buyer's own Stripe customer is left alone and no credit is left over
    assert inv["customer"] != "cus_1" and not any(stripe.credit.values())
    assert r.json()["invoice_pdf"] == "https://stripe.test/in_1.pdf"
    assert len(mails) == 1


def test_repeat_clicks_return_the_same_invoice_and_send_one_email(env):
    setup, _, mails = env
    stripe, ask = setup()
    first, second, third = ask(), ask(), ask("University of X, EIN 12-3456789")
    assert first.json()["invoice_pdf"] == second.json()["invoice_pdf"] == third.json()["invoice_pdf"]
    assert len(stripe.invoices) == 1 and len(stripe.items) == 1 and len(mails) == 1
    assert not first.json()["already_issued"] and second.json()["already_issued"]
    # a finalized invoice cannot be edited, so the buyer is told the new line is not on it
    assert not second.json()["tax_line_not_added"] and third.json()["tax_line_not_added"]


@pytest.mark.parametrize("step", ["customers", "balance_transactions", "invoices", "invoiceitems", "finalize"])
def test_a_retry_finishes_the_same_invoice_after_a_failed_step(env, step):
    setup, _, mails = env
    stripe, ask = setup()
    stripe.fail.add(step)
    assert ask().status_code == 502
    assert mails == []
    assert ask().status_code == 200
    assert [i["status"] for i in stripe.invoices.values()] == ["paid"]
    assert len(stripe.items) == 1 and len(mails) == 1 and not any(stripe.credit.values())


def test_a_fully_discounted_order_works(env):
    setup, _, _ = env
    stripe, ask = setup(amount=0, payment_status="no_payment_required")
    assert ask().status_code == 200
    assert [i["status"] for i in stripe.invoices.values()] == ["paid"]


def test_an_unpaid_session_gets_no_invoice(env):
    setup, _, mails = env
    stripe, ask = setup(payment_status="unpaid")
    assert ask().status_code == 409
    assert not stripe.invoices and not mails


def test_the_purchase_record_keeps_its_other_fields(env):
    setup, app, _ = env
    _, ask = setup()
    before = dict(app.paper_tokens_dict.get(SESSION))
    ask()
    after = app.paper_tokens_dict.get(SESSION)
    assert {k: after[k] for k in before} == before and after["invoice_id"] == "in_1"


def test_a_multi_review_order_emails_the_invoice_and_returns_no_link(env):
    setup, app, mails = env
    stripe, ask = setup()
    app.paper_tokens_dict[SESSION] = {**app.paper_tokens_dict[SESSION],
                                      "product_cfg": app.PAID_PRODUCTS["paper-review-pack-5"]}
    for r in (ask(), ask()):
        assert r.status_code == 200 and r.json()["emailed"] is True, r.text
        assert "stripe.test" not in r.text and "invoice_pdf" not in r.json()
    assert len(mails) == 1 and "https://stripe.test/in_1.pdf" in mails[0]["html"]
