/**
 * GET /.netlify/functions/suite-upgrade-offer?session_id=cs_...
 *
 * The Legroom success page asks what the Mac Suite costs this buyer (netlify/lib/suite-upgrade.mjs, SESSION_UPGRADES).
 * The Checkout Session id is the proof of purchase. checkout.mjs works the price out again; nothing here is trusted there.
 *
 *   200 { offer: { app, paid, suite, price } }  e.g. "Legroom", "$9.99", "$99.99", "$90.00"
 *   200 { offer: null }                         this order earns no upgrade, or has already used it
 *   400 { error: "invalid_request" }, 502 { error: "offer_unavailable" }
 */
import { getStore } from "@netlify/blobs";
import { SUITE_CENTS } from "../lib/bundles.mjs";
import { STORE, SESSION_ID_RE, creditForSession, sessionHash, upgradeState } from "../lib/suite-upgrade.mjs";
import { money } from "../lib/upsell.mjs";

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

export default async function handler(request) {
  if (request.method !== "GET") return json(405, { error: "method_not_allowed" });
  const sessionId = new URL(request.url).searchParams.get("session_id") || "";
  if (!SESSION_ID_RE.test(sessionId)) return json(400, { error: "invalid_request" });
  try {
    const credit = await creditForSession(sessionId);
    if (!credit || (await upgradeState(getStore(STORE), sessionHash(sessionId), "")).state === "used") return json(200, { offer: null });
    return json(200, { offer: { app: credit.label, paid: money(credit.paidCents), suite: money(SUITE_CENTS), price: money(credit.cents) } });
  } catch (err) {
    console.error("suite-upgrade-offer: lookup failed:", err?.message);
    return json(502, { error: "offer_unavailable" });
  }
}
