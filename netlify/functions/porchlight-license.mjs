/**
 * Netlify Function: the newest year key for a purchase number, and the time.
 *
 *   POST {"purchase": "<32 hex, or empty>"} -> 200 {"now": <unix seconds>, "license": "PCH1-…"}
 *
 * The app sends the purchase number inside the key it holds, and nothing else. `license` is left out when the number
 * is empty, malformed or unknown. It only reads: nothing here can add time. The number is never logged.
 */
import { readBodyText } from "../lib/body.mjs";
import { canSign, paidThroughDay, signPorchlightKey } from "../lib/porchlight-license.mjs";

const MAX_BYTES = 1024;

function json(status, body, extra = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...extra },
  });
}

export default async function handler(request) {
  if (request.method !== "POST") return json(405, { error: "method_not_allowed" }, { Allow: "POST" });
  const text = await readBodyText(request, MAX_BYTES);
  if (text === null) return json(413, { error: "too_large" });
  let purchase = "";
  try { purchase = String(JSON.parse(text)?.purchase ?? "").toLowerCase(); } catch { /* answered like an empty number */ }
  const answer = () => ({ now: Math.floor(Date.now() / 1000) });
  if (!/^[0-9a-f]{32}$/.test(purchase)) return json(200, answer());
  try {
    const day = await paidThroughDay(purchase);
    if (day === null) return json(200, answer());
    // A paid household and no way to sign: say "try later", so the app never reads it as "not renewed".
    if (!canSign()) {
      console.error("porchlight-license: PORCHLIGHT_LICENSE_PRIVATE_KEY is missing or unusable");
      return json(503, { error: "temporarily_unavailable" });
    }
    return json(200, { ...answer(), license: signPorchlightKey(purchase, day) });
  } catch (err) {
    console.error("porchlight-license: storage fault:", err?.name);
    return json(503, { error: "temporarily_unavailable" });
  }
}
