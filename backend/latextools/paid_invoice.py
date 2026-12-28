"""One paid Stripe invoice for an order that was already paid through Checkout.

An invoice moves draft -> open -> paid. The id is saved as soon as the draft exists, and every call moves that same
invoice on from whatever state it is in, so a repeat click, or a retry after a step failed, never makes a second one.

The order's amount goes on as a credit first, so the PDF reads "Total $24.00, Applied balance -$24.00, Amount due $0.00".
Marking an invoice paid_out_of_band is not enough: Stripe's PDF then still prints "$24.00 due" (test mode, 2026-12-21).
The customer is made for this one invoice, so the credit can never be spent by a subscription renewal."""
from __future__ import annotations

import datetime
import logging

logger = logging.getLogger(__name__)
API = "https://api.stripe.com/v1"
SELLER = "Purplelink LLC, 8735 Dunwoody Place #12398, Atlanta, GA 30350, USA."


class InvoiceError(Exception):
    """str() is the error code for the caller; Stripe's own text goes to the log only."""


def _checked(resp, code: str) -> dict:
    if resp.status_code >= 300:
        logger.error("%s: %s", code, resp.text[:300])
        raise InvoiceError(code)
    return resp.json()


async def ensure_paid_invoice(client, key: str, *, session_id: str, session: dict, email: str, tax_id_line: str,
                              invoice_id: str, save_id) -> tuple[dict, bool]:
    """(the paid invoice, whether it was already paid before this call). `save_id(id)` persists a new invoice's id."""
    auth = {"Authorization": f"Bearer {key}"}

    async def post(path: str, data: dict, code: str, idem: str = "") -> dict:
        headers = {**auth, "Idempotency-Key": idem} if idem else auth
        return _checked(await client.post(f"{API}/{path}", headers=headers, data=data), code)

    ref = session_id[-8:]
    amount, currency = int(session.get("amount_total") or 0), session.get("currency") or "usd"
    created = session.get("created")
    paid_on = f" on {datetime.datetime.fromtimestamp(created, datetime.timezone.utc):%Y-%m-%d}" if created else ""
    invoice = None
    if invoice_id:
        invoice = _checked(await client.get(f"{API}/invoices/{invoice_id}", headers=auth), "stripe_invoice_failed")
        if invoice.get("status") == "paid":
            return invoice, True
        if invoice.get("status") in ("void", "uncollectible"):   # closed by hand in Stripe: issue a new one
            invoice = None

    if invoice is None:
        # The key names the invoice being replaced, so two clicks at once share one and a reissue still gets its own.
        idem = f"pl-invoice-{session_id}-{invoice_id or 'first'}"
        buyer = session.get("customer_details") or {}
        fields = {"email": email or "ben@purplelink.llc", "name": buyer.get("name") or ""}
        fields |= {f"address[{k}]": v for k, v in (buyer.get("address") or {}).items()}
        customer = (await post("customers", {k: v for k, v in fields.items() if v},
                               "stripe_customer_failed", f"{idem}-customer")).get("id")
        if amount:
            await post(f"customers/{customer}/balance_transactions",
                       {"amount": str(-amount), "currency": currency, "description": f"Paid online, session {ref}"},
                       "stripe_credit_failed", f"{idem}-credit")
        invoice = await post("invoices", {
            "customer": customer,
            "collection_method": "send_invoice",
            "days_until_due": "0",
            "auto_advance": "false",
            "pending_invoice_items_behavior": "exclude",
            "description": f"Paid in full online{paid_on}. Nothing is due. Purplelink Paper Review, Stripe session {ref}.",
            "footer": tax_id_line + ("\n" if tax_id_line else "") + SELLER,
        }, "stripe_invoice_failed", idem)
        save_id(invoice["id"])

    iid = invoice["id"]
    if invoice.get("status") == "draft":
        if not ((invoice.get("lines") or {}).get("data")):
            await post("invoiceitems", {
                "customer": invoice["customer"],
                "invoice": iid,
                "amount": str(amount),
                "currency": currency,
                "description": f"AI Paper Review (Stripe session {ref})",
            }, "stripe_invoice_item_failed")
        invoice = await post(f"invoices/{iid}/finalize", {"auto_advance": "false"}, "stripe_finalize_failed")
    if invoice.get("status") == "open":   # normally the credit has already paid it when it was finalized
        invoice = await post(f"invoices/{iid}/pay", {"paid_out_of_band": "true"}, "stripe_invoice_pay_failed")
    if invoice.get("status") != "paid":
        logger.error("invoice %s ended as %s", iid, invoice.get("status"))
        raise InvoiceError("stripe_invoice_pay_failed")
    return invoice, False
