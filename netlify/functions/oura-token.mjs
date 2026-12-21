/**
 * Token exchange and refresh for "Sign in with Oura" in the haea iOS app.
 *
 * Oura asks for the client secret on both calls, even with PKCE, and a secret cannot be kept inside an app.
 * This function adds it. It keeps nothing: no token, code or health data is stored or logged, and health
 * data never comes here (the app reads it from Oura directly).
 *
 * POST /.netlify/functions/oura-token   (application/x-www-form-urlencoded)
 *   grant_type=authorization_code & code & code_verifier
 *   grant_type=refresh_token & refresh_token
 *   200 { access_token, refresh_token, expires_in, token_type }
 *   400 { error: "invalid_request" | "unsupported_grant_type" | "invalid_grant" }
 *   405 { error: "method_not_allowed" }
 *   429 { error: "rate_limited" }        this function's daily cap, or Oura's own limit
 *   502 { error: "upstream_error" }      Oura unreachable, or an answer without tokens
 *   503 { error: "not_configured" }      the env vars below are not set
 *
 * The redirect URI is fixed here and never read from the request. There is no retry: a refresh token works
 * once, so a second try after an unclear failure could end the connection.
 *
 * Blobs: "rate-limits" only (a hash of the IP address, per UTC day).
 *
 * Required env vars: OURA_CLIENT_ID, OURA_CLIENT_SECRET.
 */
import { clientIp, overDailyLimit } from "../lib/ratelimit.mjs";
import { readForm } from "../lib/body.mjs";
import { OURA_REDIRECT_URI, OURA_TOKEN_URL } from "../lib/oura.mjs";

// Many phones can share one carrier address, so the cap is generous. A phone needs a few calls a day.
const DAILY_LIMIT = 500;
const UPSTREAM_TIMEOUT_MS = 8000;
const TOKEN_SHAPE = /^[\x21-\x7e]{1,4096}$/;
const VERIFIER_SHAPE = /^[A-Za-z0-9\-._~]{43,128}$/;

function json(status, body, extra = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", Pragma: "no-cache", ...extra },
  });
}

// The fields to send to Oura, or null when the request lacks something.
function grantFields(form) {
  if (form.grant_type === "authorization_code") {
    if (!TOKEN_SHAPE.test(form.code || "") || !VERIFIER_SHAPE.test(form.code_verifier || "")) return null;
    return { code: form.code, code_verifier: form.code_verifier, redirect_uri: OURA_REDIRECT_URI };
  }
  if (!TOKEN_SHAPE.test(form.refresh_token || "")) return null;
  return { refresh_token: form.refresh_token };
}

export default async function handler(request) {
  if (request.method !== "POST") return json(405, { error: "method_not_allowed" }, { Allow: "POST" });

  const clientId = process.env.OURA_CLIENT_ID;
  const clientSecret = process.env.OURA_CLIENT_SECRET;
  if (!clientId || !clientSecret) return json(503, { error: "not_configured" });

  const form = await readForm(request);
  if (!["authorization_code", "refresh_token"].includes(form.grant_type)) {
    return json(400, { error: form.grant_type ? "unsupported_grant_type" : "invalid_request" });
  }
  const fields = grantFields(form);
  if (!fields) return json(400, { error: "invalid_request" });

  if (await overDailyLimit("oura-token", clientIp(request), DAILY_LIMIT)) {
    return json(429, { error: "rate_limited" });
  }

  let upstream;
  let data;
  try {
    upstream = await fetch(OURA_TOKEN_URL, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json", "User-Agent": "haea/1.0" },
      body: new URLSearchParams({
        grant_type: form.grant_type,
        ...fields,
        client_id: clientId,
        client_secret: clientSecret,
      }).toString(),
      redirect: "error",
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });
    data = await upstream.json().catch(() => null);
  } catch (err) {
    console.error("oura-token: upstream unreachable", err?.name);
    return json(502, { error: "upstream_error" });
  }

  if (upstream.ok && typeof data?.access_token === "string" && data.access_token) {
    return json(200, {
      access_token: data.access_token,
      refresh_token: data.refresh_token,
      expires_in: data.expires_in,
      token_type: data.token_type,
    });
  }
  if (upstream.status === 429) {
    const wait = upstream.headers.get("retry-after");
    return json(429, { error: "rate_limited" }, /^\d{1,6}$/.test(wait || "") ? { "Retry-After": wait } : {});
  }
  // Only a refused grant means "connect again". Anything else (a wrong client secret, say) is our fault, and
  // the app must keep its tokens.
  if (data?.error === "invalid_grant") return json(400, { error: "invalid_grant" });
  console.error("oura-token: Oura answered", upstream.status);
  return json(502, { error: "upstream_error" });
}
