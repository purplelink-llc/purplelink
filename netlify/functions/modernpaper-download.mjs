/**
 * Netlify Function — ModernPaper delivery. One private Blobs store, three doors: public download, purchase, update channel.
 *
 * There is ONE app. It runs free for 7 days and a license key (MP1-…, the shared PurplelinkLicenseV1 scheme in netlify/lib/license.mjs) keeps
 * it unlocked, the way ModernTex does. So the download is public and the same file serves trial users, buyers and
 * Sparkle. Part of the Mac Suite and the custom bundles (2026-11-27): a Suite session or a bundle that names ModernPaper unlocks the same download.
 *
 *   Public download (the trial; no session):
 *     GET /.netlify/functions/modernpaper-download?download=1   -> newest ModernPaper-x.y.z.dmg   (?trial=1 is the same, kept for old links)
 *
 *   Purchase (browser, after Stripe Checkout):
 *     GET /.netlify/functions/modernpaper-download?session_id=cs_…            -> JSON {license, files:[…]}
 *     GET /.netlify/functions/modernpaper-download?session_id=cs_…&file=<dmg> -> the DMG
 *     `license` is the buyer's key, derived from the Stripe session id, so it matches the receipt email and the success page.
 *
 *   Updates (Sparkle inside the app, never a browser):
 *     GET /.netlify/functions/modernpaper-download?feed=1                       -> appcast.xml
 *     GET /.netlify/functions/modernpaper-download?update=<dmg>                 -> the DMG
 *     GET /.netlify/functions/modernpaper-download?stats=1                      -> download counts (JSON)
 *     All three require the header  X-ModernPaper-Channel: <MODERNPAPER_UPDATE_TOKEN>, which the app is built with
 *     and sends on every Sparkle request. It keeps the update channel off the open web; it is not a license check.
 *
 * The DMGs and appcast are NOT part of the published site. They live only in the private `modernpaper-files` Blobs
 * store (the release script in the ModernPaper repo uploads them; see docs/products/modernpaper.md, "Delivery"). Responses stream
 * straight from Blobs, which keeps a large disk image clear of the 6 MB buffered-response limit. Each served `update=<dmg>` also
 * increments a plain counter in the `modernpaper-stats` store — requests, not confirmed completions.
 * Served trial and purchase downloads are counted too, under public:, buyer: and day: keys kept apart from the
 * update counter, so updates never inflate new-download numbers (netlify/lib/download-counts.mjs).
 */
import { createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";
import { countServed, countUpdate, readStats } from "../lib/download-counts.mjs";
import { latestReleasedDmg } from "../lib/release-pick.mjs";
import { bundleHasPart } from "../lib/bundles.mjs";
import { SESSION_EXPAND, withAddons } from "../lib/addons.mjs";
import { issueLicense } from "../lib/license.mjs";
import { revocationFor, REVOKED_DETAIL } from "../lib/refunds.mjs";
import { stripeFetchAny } from "../lib/stripe-account.mjs";
import { orderSettled } from "../lib/order-settled.mjs";

const STRIPE_API = "https://api.stripe.com/v1";
const FILE_STORE = "modernpaper-files";
const STATS_STORE = "modernpaper-stats";
const PRODUCT_KEY = "modernpaper";
const SUITE_KEY = "app-suite";
const DMG_NAME = /^ModernPaper-\d+\.\d+\.\d+\.dmg$/;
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
    console.error("modernpaper-download: stripe request failed:", err?.name, err?.message);
    return { error: json(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." }) };
  }
  // A Stripe 429 or 5xx says nothing about the link: answer "try again", not "not valid" (a good link must never
  // be told it is wrong because Stripe had a bad minute).
  if (resp.status === 429 || resp.status >= 500) {
    console.error(`modernpaper-download: stripe answered ${resp.status} for a session lookup`);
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
  if (bought !== PRODUCT_KEY && bought !== SUITE_KEY && !bundleHasPart(bought, session.metadata, "modernpaper")) {
    return { error: json(403, { error: "not_entitled", detail: "This order is for a different product." }) };
  }
  return { session };
}

/** The newest released DMG in the store; beta-channel versions are left out (netlify/lib/release-pick.mjs). */
async function latestDmgName(store, pattern = DMG_NAME) {
  return latestReleasedDmg(store, pattern);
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
 * (`…/modernpaper-download?update=`) collapses to `…/functions/ModernPaper-1.0.0.dmg`,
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
    /url="[^"]*\/(ModernPaper-\d+\.\d+\.\d+\.dmg)"/g,
    (_m, name) => `url="https://purplelink.llc/.netlify/functions/modernpaper-download?update=${name}"`,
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

async function handleRequest(request) {
  if (request.method !== "GET" && request.method !== "HEAD") return json(405, { error: "method_not_allowed" });
  const url = new URL(request.url);
  const store = getStore(FILE_STORE);

  // --- Public download (the 7-day trial) --------------------------------------------
  // No session, no token: anyone may take the app. The only thing worth guarding
  // is bandwidth, so one address gets a generous daily cap rather than none.
  if (url.searchParams.get("download") === "1" || url.searchParams.get("trial") === "1") {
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
    const name = await latestDmgName(store);
    if (!name) return json(404, { error: "no_release", detail: "No download is available right now." });
    const res = await streamBlob(store, name, "application/x-apple-diskimage", `attachment; filename="${name}"`);
    if (res.ok) await countServed(STATS_STORE, request, "public", name, "modernpaper-download");
    return res;
  }

  // --- Update channel (Sparkle) -------------------------------------------------
  const wantsFeed = url.searchParams.get("feed") === "1";
  const updateFile = url.searchParams.get("update") || "";
  const wantsStats = url.searchParams.get("stats") === "1";
  if (wantsFeed || updateFile || wantsStats) {
    const expected = Netlify.env.get("MODERNPAPER_UPDATE_TOKEN") || "";
    const presented = request.headers.get("x-modernpaper-channel") || "";
    if (!expected || !timingSafeEqual(presented, expected)) {
      return json(403, { error: "forbidden", detail: "Updates are delivered inside ModernPaper." });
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
    await countUpdate(STATS_STORE, request, updateFile, "modernpaper-download");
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
      // The same key the receipt email and the success page carry (licenseKeysForSession); it is derived from the session id, so it never changes. null when signing is not configured.
      license: issueLicense(PRODUCT_KEY, {
        sessionId: session.id || sessionId,
        seedB64: Netlify.env.get("PURPLELINK_LICENSE_PRIVATE_KEY"),
        publicB64: Netlify.env.get("PURPLELINK_LICENSE_PUBLIC_KEY") || undefined,
      }),
      files: [{
        key: latest,
        label: `ModernPaper ${version} for macOS (disk image)`,
        url: `/.netlify/functions/modernpaper-download?session_id=${encodeURIComponent(sessionId)}&file=${encodeURIComponent(latest)}`,
      }],
    });
  }
  // A buyer may fetch any released version, not only the newest — an older Mac may need it.
  if (!DMG_NAME.test(fileKey)) return json(404, { error: "unknown_file" });
  const res = await streamBlob(store, fileKey, "application/x-apple-diskimage", `attachment; filename="${fileKey}"`);
  if (res.ok) await countServed(STATS_STORE, request, "buyer", fileKey, "modernpaper-download");
  return res;
}

// The newest-release pick throws when the appcast cannot be read (netlify/lib/release-pick.mjs): without it a beta
// could go out as the release. Answer "try again" rather than crash or serve the beta.
export default async function handler(request) {
  try {
    return await handleRequest(request);
  } catch (err) {
    if (err?.message !== "appcast_unreadable") throw err;
    const res = json(503, { error: "temporarily_unavailable", detail: "The download is briefly unavailable. Try again in a minute." });
    res.headers.set("Retry-After", "60");
    return res;
  }
}
