/**
 * Netlify Function: POST /.netlify/functions/heard { session_id, answer }
 *
 * Stores the optional "How did you first hear about us?" answer from a thank-you page (site/heard.js) as an empty
 * record named <answer>/<session id>. No email, name or IP address is kept. The session is not looked up in Stripe:
 * sales.mjs joins answers to paid sessions, so an answer for an unpaid or made-up session is never counted.
 */
import { getStore } from "@netlify/blobs";
import { HEARD_CODES, HEARD_STORE } from "../lib/heard.mjs";
import { clientIp, overDailyLimit } from "../lib/ratelimit.mjs";

const SESSION_RE = /^cs_(live|test)_[A-Za-z0-9]{10,200}$/;
const DAILY_LIMIT = 20;

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

export default async function handler(request) {
  if (request.method !== "POST") return json(405, { error: "method_not_allowed" });
  const body = await request.json().catch(() => null);
  const sessionId = body && typeof body.session_id === "string" ? body.session_id : "";
  const answer = body && typeof body.answer === "string" ? body.answer : "";
  if (!SESSION_RE.test(sessionId) || !HEARD_CODES.includes(answer)) return json(400, { error: "invalid_request" });
  if (await overDailyLimit("heard", clientIp(request), DAILY_LIMIT)) return json(429, { error: "rate_limited" });
  try {
    const store = getStore(HEARD_STORE);
    await store.set(`${answer}/${sessionId}`, "1");
    // One answer per order: a second one replaces the first.
    await Promise.all(HEARD_CODES.filter((c) => c !== answer).map((c) => store.delete(`${c}/${sessionId}`)));
  } catch (err) {
    console.error("heard: store failed", err?.message);
    return json(503, { error: "unavailable" });
  }
  return json(200, { saved: true });
}
