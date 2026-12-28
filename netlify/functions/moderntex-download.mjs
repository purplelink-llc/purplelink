/**
 * Netlify Function — ModernTex delivery. Two doors, one private Blobs store.
 *
 *   Purchase (browser, after Stripe Checkout):
 *     GET /.netlify/functions/moderntex-download?session_id=cs_…            -> JSON {files:[…]}
 *     GET /.netlify/functions/moderntex-download?session_id=cs_…&file=<dmg> -> the DMG
 *
 *   Free trial (public, no session — the 7-day trial edition):
 *     GET /.netlify/functions/moderntex-download?trial=1                      -> newest trial DMG
 *     From 1.4.0 there is one DMG: the trial door serves the same newest build buyers get, and the key
 *     is the paywall. Older Trial-named DMGs stay in the store for old links and are served only while
 *     the newest build is older than 1.4.0.
 *
 *   Updates (Sparkle inside the app, never a browser):
 *     GET /.netlify/functions/moderntex-download?feed=1                       -> appcast.xml
 *     GET /.netlify/functions/moderntex-download?update=<dmg>                 -> the DMG
 *     GET /.netlify/functions/moderntex-download?stats=1                      -> download counts (JSON)
 *     All three require the header  X-ModernTex-Channel: <MODERNTEX_UPDATE_TOKEN>,
 *     which build.sh compiles into the app and UpdaterService sends on every
 *     Sparkle request. The token is a shared secret in a shipped binary, so it
 *     keeps the update channel off the open web rather than defeating a
 *     determined reverse-engineer; the purchase door is what the paywall rests on.
 *     `stats` piggybacks on the same guard purely because it's convenient, not
 *     because the counts are sensitive — it's for `curl -H` from a terminal, not
 *     anything the app itself calls.
 *
 * The DMGs and appcast are NOT part of the published site. They live only in the
 * private `moderntex-files` Blobs store (scripts/publish-release.sh in the ModernTex repo
 * uploads them). Responses stream straight from Blobs, which keeps a 13 MB disk
 * image clear of the 6 MB buffered-response limit. Each served `update=<dmg>` also
 * increments a plain counter in the `moderntex-stats` store (see `stats=1` above) —
 * counts requests, not confirmed completions or unique machines.
 * Served trial and purchase downloads are counted too, under public:, buyer: and day: keys kept apart from the
 * update counter, so updates never inflate new-download numbers (netlify/lib/download-counts.mjs).
 */
import { createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { countServed, countUpdate, readStats } from "../lib/download-counts.mjs";
import { latestReleasedDmg } from "../lib/release-pick.mjs";
import { bundleHasPart } from "../lib/bundles.mjs";
import { SESSION_EXPAND, withAddons } from "../lib/addons.mjs";
import { revocationFor, REVOKED_DETAIL } from "../lib/refunds.mjs";
import { trialCookieFor } from "../lib/attr-cookie.mjs";
import { countryCode } from "../lib/visitor-cookie.mjs";
import { stripeFetchAny } from "../lib/stripe-account.mjs";
import { orderSettled } from "../lib/order-settled.mjs";

const STRIPE_API = "https://api.stripe.com/v1";
const FILE_STORE = "moderntex-files";
const STATS_STORE = "moderntex-stats";
const PRODUCT_KEY = "moderntex";
const SUITE_KEY = "app-suite";
const SEATS_KEY = "moderntex-seats";
// x.y.z, or x.y.z-beta.N (beta N of the coming x.y.z). Betas are served by name; the newest-DMG pick skips them.
const DMG_NAME = /^ModernTex-\d+\.\d+\.\d+(?:-beta\.\d+)?\.dmg$/;
const TRIAL_DMG_NAME = /^ModernTex-Trial-\d+\.\d+\.\d+\.dmg$/;
const TRIAL_DAILY_LIMIT = 20;

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "private, no-store" },
  });
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function loadSession(sessionId) {
  const secretKey = Netlify.env.get("STRIPE_SECRET_KEY");
  if (!secretKey) return { error: json(500, { error: "misconfigured", detail: "STRIPE_SECRET_KEY not set." }) };
  let resp;
  try {
    resp = await stripeFetchAny(`${STRIPE_API}/checkout/sessions/${sessionId}?${SESSION_EXPAND}`, {
      headers: { Authorization: `Bearer ${secretKey}` },
    });
  } catch (err) {
    console.error("moderntex-download: stripe request failed:", err?.name, err?.message);
    return { error: json(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." }) };
  }
  // A Stripe 429 or 5xx says nothing about the link: answer "try again", not "not valid" (a good link must never
  // be told it is wrong because Stripe had a bad minute).
  if (resp.status === 429 || resp.status >= 500) {
    console.error(`moderntex-download: stripe answered ${resp.status} for a session lookup`);
    return { error: json(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." }) };
  }
  if (!resp.ok) return { error: json(403, { error: "session_not_found", detail: "That download link is not valid for this store." }) };
  // A second app added at checkout is read from the paid line items (netlify/lib/addons.mjs), so its download unlocks too.
  const session = withAddons(await resp.json());
  if (!orderSettled(session)) return { error: json(403, { error: "not_paid", detail: "This order has not been paid." }) };
  // A fully refunded or disputed order no longer gets the file (netlify/lib/refunds.mjs).
  if (await revocationFor(session)) return { error: json(403, { error: "refunded", detail: REVOKED_DETAIL }) };
  // The Mac Suite, and a custom bundle that names this app, or a single-app order with it added at checkout, include it, so their sessions unlock the same download.
  const bought = session.metadata?.product || "";
  if (bought !== PRODUCT_KEY && bought !== SUITE_KEY && bought !== SEATS_KEY && !bundleHasPart(bought, session.metadata, "moderntex")) {
    return { error: json(403, { error: "not_entitled", detail: "This order is for a different product." }) };
  }
  return { session };
}

/** The newest released DMG in the store; beta-channel versions are left out (netlify/lib/release-pick.mjs). */
async function latestDmgName(store, pattern = DMG_NAME) {
  return latestReleasedDmg(store, pattern);
}

/** From 1.4.0 there is one DMG (a 7-day trial, then a license key), so the trial door serves the newest
 *  build buyers get. Before that, the retired Trial-named DMGs are the only safe trial download. */
const UNIFIED_FROM = [1, 4, 0];
async function trialDmgName(store) {
  const latest = await latestDmgName(store);
  if (latest) {
    const v = latest.match(/\d+/g).map(Number);
    for (let i = 0; i < 3; i++) {
      if (v[i] !== UNIFIED_FROM[i]) { if (v[i] > UNIFIED_FROM[i]) return latest; break; }
      if (i === 2) return latest;
    }
  }
  return latestDmgName(store, TRIAL_DMG_NAME);
}

async function streamBlob(store, key, type, disposition) {
  let stream, meta;
  try {
    const r = await store.getWithMetadata(key, { type: "stream" });
    if (!r) return json(404, { error: "file_unavailable", detail: "That file is not available. Contact ben@purplelink.llc." });
    stream = r.data; meta = r.metadata || {};
  } catch (err) {
    return json(500, { error: "file_unavailable", detail: "The file is temporarily unavailable. Contact ben@purplelink.llc." });
  }
  const headers = {
    "Content-Type": type,
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
  };
  if (disposition) headers["Content-Disposition"] = disposition;
  if (meta.size) headers["Content-Length"] = String(meta.size);
  return new Response(stream, { status: 200, headers });
}

/**
 * The appcast, with every enclosure URL rewritten to the canonical update door.
 *
 * Sparkle's `generate_appcast --download-url-prefix` resolves each filename as a
 * relative URL against the prefix, so a prefix carrying a query string
 * (`…/moderntex-download?update=`) collapses to `…/functions/ModernTex-1.0.0.dmg`,
 * which 404s and breaks in-app updates. publish-release.sh now post-processes its own
 * output, but the feed is rewritten here too so a stale or hand-uploaded appcast
 * in the store can never ship a dead download link to installed copies.
 * The EdDSA signature covers the DMG, not the URL, so rewriting is safe.
 */
async function serveFeed(store) {
  let xml;
  try {
    xml = await store.get("appcast.xml", { type: "text" });
  } catch (err) {
    xml = null;
  }
  if (!xml) return json(404, { error: "file_unavailable", detail: "No update feed is staged." });
  const fixed = xml.replace(
    /url="[^"]*\/(ModernTex-\d+\.\d+\.\d+(?:-beta\.\d+)?\.dmg)"/g,
    (_m, name) => `url="https://purplelink.llc/.netlify/functions/moderntex-download?update=${name}"`,
  );
  return new Response(fixed, {
    status: 200,
    headers: {
      "Content-Type": "application/rss+xml; charset=utf-8",
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

async function handleRequest(request, context) {
  if (request.method !== "GET" && request.method !== "HEAD") return json(405, { error: "method_not_allowed" });
  const url = new URL(request.url);
  const store = getStore(FILE_STORE);

  // --- Free trial (public) --------------------------------------------------------
  // No session, no token: anyone may take the trial. The only thing worth guarding
  // is bandwidth, so one address gets a generous daily cap rather than none.
  if (url.searchParams.get("trial") === "1") {
    const ip = request.headers.get("x-nf-client-connection-ip") || request.headers.get("x-forwarded-for") || "unknown";
    const day = new Date().toISOString().slice(0, 10);
    const rl = getStore("rate-limits");
    const key = `rl:trial:${day}:${createHash("sha256").update(ip).digest("hex").slice(0, 16)}`;
    // The cap is best effort: a Blobs hiccup in the rate-limit store must not refuse a download.
    try {
      const n = parseInt((await rl.get(key)) || "0", 10) || 0;
      if (n >= TRIAL_DAILY_LIMIT) return json(429, { error: "rate_limited", detail: "Too many downloads from this address today." });
      await rl.set(key, String(n + 1));
    } catch (err) { console.error("rate limit store unavailable, serving the download:", err?.message); }
    const name = await trialDmgName(store);
    if (!name) return json(404, { error: "no_trial", detail: "No trial build is available right now." });
    const res = await streamBlob(store, name, "application/x-apple-diskimage", `attachment; filename="${name}"`);
    // Ad attribution that survives the trial: see netlify/lib/attr-cookie.mjs. Never allowed to break the download.
    if (res.ok) {
      await countServed(STATS_STORE, request, "public", name, "moderntex-download");
      const cookie = trialCookieFor(request, url, countryCode(request, context));
      if (cookie) { try { res.headers.append("Set-Cookie", cookie); } catch { /* the download still goes out */ } }
    }
    return res;
  }

  // --- Update channel (Sparkle) -------------------------------------------------
  const wantsFeed = url.searchParams.get("feed") === "1";
  const updateFile = url.searchParams.get("update") || "";
  const wantsStats = url.searchParams.get("stats") === "1";
  if (wantsFeed || updateFile || wantsStats) {
    const expected = Netlify.env.get("MODERNTEX_UPDATE_TOKEN") || "";
    const presented = request.headers.get("x-moderntex-channel") || "";
    if (!expected || !timingSafeEqual(presented, expected)) {
      return json(403, { error: "forbidden", detail: "Updates are delivered inside ModernTex." });
    }
    if (wantsFeed) return serveFeed(store);
    if (wantsStats) {
      // Same shared secret as the update channel gates this too — it's read-only
      // and non-sensitive (just counts), but there's no reason to expose it wider
      // than the channel that already requires the token, e.g. to curl -H.
      // downloads = Sparkle updates by file; public/buyer = trial and purchase downloads; byDay = those two per UTC day.
      return json(200, await readStats(STATS_STORE));
    }
    if (!DMG_NAME.test(updateFile)) return json(400, { error: "bad_file" });
    // Counted as a download the moment we decide to serve it — matching the trial
    // counter above, this does not confirm the client received every byte, only
    // that Sparkle asked for this exact file and was handed it.
    await countUpdate(STATS_STORE, request, updateFile, "moderntex-download");
    return streamBlob(store, updateFile, "application/x-apple-diskimage", `attachment; filename="${updateFile}"`);
  }

  // --- Purchase door (Stripe Checkout session as bearer token) --------------------
  const sessionId = url.searchParams.get("session_id") || "";
  const fileKey = url.searchParams.get("file") || "";
  if (!/^cs_[A-Za-z0-9_]{10,200}$/.test(sessionId)) {
    return json(400, { error: "bad_session_id", detail: "Missing or malformed session_id." });
  }
  const { error, session } = await loadSession(sessionId);
  if (error) return error;

  const latest = await latestDmgName(store);
  if (!latest) return json(500, { error: "file_unavailable", detail: "No release is staged. Contact ben@purplelink.llc." });

  if (!fileKey) {
    const version = latest.match(/\d+\.\d+\.\d+/)[0];
    return json(200, {
      product: PRODUCT_KEY,
      // The success page reads this to tell the Reddit pixel about the sale (the page cannot read the pl_attr cookie).
      reddit_ad: session.metadata?.reddit_ad === "1",
      files: [{
        key: latest,
        label: `ModernTex ${version} for macOS (disk image)`,
        url: `/.netlify/functions/moderntex-download?session_id=${encodeURIComponent(sessionId)}&file=${encodeURIComponent(latest)}`,
      }],
    });
  }
  // A buyer may fetch any released version, not only the newest — an older Mac may need it.
  if (!DMG_NAME.test(fileKey)) return json(404, { error: "unknown_file" });
  const res = await streamBlob(store, fileKey, "application/x-apple-diskimage", `attachment; filename="${fileKey}"`);
  if (res.ok) await countServed(STATS_STORE, request, "buyer", fileKey, "moderntex-download");
  return res;
}

// The newest-release pick throws when the appcast cannot be read (netlify/lib/release-pick.mjs): without it a beta
// could go out as the release. Answer "try again" rather than crash or serve the beta.
export default async function handler(request, context) {
  try {
    return await handleRequest(request, context);
  } catch (err) {
    if (err?.message !== "appcast_unreadable") throw err;
    const res = json(503, { error: "temporarily_unavailable", detail: "The download is briefly unavailable. Try again in a minute." });
    res.headers.set("Retry-After", "60");
    return res;
  }
}
