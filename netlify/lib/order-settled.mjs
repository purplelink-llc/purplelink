// Is a one-time Checkout order owed its delivery?
//
// Stripe marks a paid order payment_status "paid". An order made free by a 100%-off promotion code (a comp, a
// tester, an early reviewer) completes instead with "no_payment_required" and a $0 total (stripe-webhook.mjs,
// incident 2026-10-23). Both are owed the download or key. A subscription-mode session can also read
// "no_payment_required" at $0 when it starts a free trial; that is not a one-time order, so mode must be "payment".
export function orderSettled(session) {
  if (!session || typeof session !== "object") return false;
  if (session.payment_status === "paid") return true;
  return session.payment_status === "no_payment_required" && session.mode === "payment" &&
    (session.status === undefined || session.status === "complete") && Number(session.amount_total ?? 0) === 0;
}
