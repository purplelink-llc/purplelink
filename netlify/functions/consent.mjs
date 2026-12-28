/**
 * Netlify Function: the visitor's cookie choice. POST { choice: "allow" | "decline" } from the consent prompt or the
 * footer's "Cookie choices" button (site/analytics.js). It sets pl_consent and, on allow, mints pl_vid; on decline it
 * expires pl_vid and the trial cookie pl_attr. Under Do Not Track or Global Privacy Control it sets no cookie and says so. Same-origin only.
 * Answers 200 { cs } so the page knows the state it is now in. See netlify/lib/visitor-cookie.mjs.
 */
import { gpcRequested, readCookie, setConsent, setVid, expireVid, expireAttr, expireTracking, mintVid, VID_COOKIE, VID_RE, withCookies } from "../lib/visitor-cookie.mjs";

const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });
const SITE_HOSTS = new Set(["purplelink.llc", "www.purplelink.llc"]);

export default async function handler(request) {
  if (request.method !== "POST") return new Response("", { status: 405 });
  const origin = request.headers.get("origin");
  if (origin) {
    let host = "";
    try { host = new URL(origin).hostname; } catch { /* bad origin */ }
    if (!SITE_HOSTS.has(host) && host !== "localhost") return json(403, { error: "forbidden" });
  }
  let b;
  try { b = JSON.parse(await request.text()); } catch { return json(400, { error: "invalid_request" }); }
  if (!b || (b.choice !== "allow" && b.choice !== "decline")) return json(400, { error: "invalid_request" });
  const existing = readCookie(request, VID_COOKIE);
  if (request.headers.get("dnt") === "1" || gpcRequested(request)) {
    return withCookies(json(200, { cs: "gpc" }), expireTracking(request));
  }
  if (b.choice === "decline") return withCookies(json(200, { cs: "declined" }), [setConsent("0"), expireVid(), expireAttr()]);
  const id = VID_RE.test(existing) ? existing : mintVid();
  return withCookies(json(200, { cs: "granted" }), [setConsent("1"), ...(id === existing ? [] : [setVid(id)])]);
}
