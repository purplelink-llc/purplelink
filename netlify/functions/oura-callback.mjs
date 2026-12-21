/**
 * Where Oura sends the browser after "Sign in with Oura" in the haea iOS app. It passes the answer on to
 * the app and does nothing else: nothing is stored or logged. The code in the address works once, for ten
 * minutes, and only together with the PKCE verifier that stays in the app.
 *
 * GET https://purplelink.llc/oauth/oura/callback?code&state   (or ?error&state)
 *   302 haea://oura-callback?...   only code, state and error are passed on
 *   405 any other method
 *
 * Env: none.
 */
import { HAEA_CALLBACK } from "../lib/oura.mjs";

export const config = { path: "/oauth/oura/callback" };

const PASSED_ON = ["code", "state", "error"];
const MAX_VALUE = 2048;

export default async function handler(request) {
  const headers = { "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" };
  if (request.method !== "GET") return new Response("Method not allowed", { status: 405, headers: { ...headers, Allow: "GET" } });
  const incoming = new URL(request.url).searchParams;
  const outgoing = new URLSearchParams();
  for (const name of PASSED_ON) {
    const value = incoming.get(name);
    if (value && value.length <= MAX_VALUE) outgoing.set(name, value);
  }
  const query = outgoing.toString();
  return new Response(null, { status: 302, headers: { ...headers, Location: query ? `${HAEA_CALLBACK}?${query}` : HAEA_CALLBACK } });
}
