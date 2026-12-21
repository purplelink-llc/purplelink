/**
 * Netlify Function: marks the owner's own browser so its visits are not counted (track.mjs drops events from a browser
 * that carries pl_owner=1). GET /.netlify/functions/owner-mark?t=<token> sets it (two years); ?t=<token>&off=1 clears it.
 * The token is the PL_OWNER_TOKEN env var; with it unset the function does nothing, so it cannot be used before the
 * owner has chosen a token. The cookie holds "1" and nothing else.
 */
import { safeEqual } from "../lib/auth.mjs";
import { OWNER_COOKIE } from "../lib/visitor-cookie.mjs";

export default async function handler(request) {
  const token = (typeof Netlify !== "undefined" && Netlify.env.get("PL_OWNER_TOKEN")) || "";
  const given = new URL(request.url).searchParams.get("t") || "";
  if (!token || token.length < 16 || !given || !safeEqual(given, token)) return new Response("Not found", { status: 404 });
  const off = new URL(request.url).searchParams.get("off") === "1";
  const res = new Response(off ? "This browser is counted again." : "This browser is now excluded from the counts.", {
    status: 200, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" },
  });
  res.headers.append("set-cookie", `${OWNER_COOKIE}=${off ? "" : "1"}; Path=/; Max-Age=${off ? 0 : 2 * 365 * 86400}; HttpOnly; Secure; SameSite=Lax`);
  return res;
}
