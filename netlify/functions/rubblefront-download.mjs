// RubbleFront: download gate for the game bought on this site.
//
// GET /.netlify/functions/rubblefront-download?session_id=cs_...
//   -> JSON: one entry per platform (file name, size, part size and count, url)
// GET /.netlify/functions/rubblefront-download?session_id=cs_...&file=<name>.zip&part=<n>
//   -> part n of that zip
//
// A paid download only: no license key, no trial, no updater, sold on its own (no Suite or bundle entitlement).
//
// The zips are over 100 MB, and a streamed function response is capped at 20 MB and 60 seconds, so each zip is
// stored in Netlify Blobs store "rubblefront-files" as parts of a few MB (<name>.part00, .part01, ...), plus one
// manifest per platform (windows.json, macos.json). The success page fetches the parts in order and joins them.
// The manifest is the only place the current version is written down, so an update needs no build:
// scripts/upload_rubblefront.py uploads the new parts and then replaces the manifests.

import { getStore } from "@netlify/blobs";
import { countServed } from "../lib/download-counts.mjs";
import { revocationFor, REVOKED_DETAIL } from "../lib/refunds.mjs";
import { SESSION_EXPAND, withAddons } from "../lib/addons.mjs";
import { stripeFetchAny } from "../lib/stripe-account.mjs";
import { orderSettled } from "../lib/order-settled.mjs";

const STRIPE_API = "https://api.stripe.com/v1";
const FILE_STORE = "rubblefront-files";
const STATS_STORE = "rubblefront-stats";
const PRODUCT_KEY = "rubblefront";
const PLATFORMS = [
  { key: "windows", label: "Windows (64-bit)" },
  { key: "macos", label: "macOS (Apple silicon and Intel)" },
];
const FILE_RE = /^RubbleFront-\d+\.\d+\.\d+-(windows|macos)\.zip$/;
const PART_RE = /^\d{1,2}$/;

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "private, no-store" },
  });
}

/** The Stripe Checkout Session behind the success link: paid, not refunded, and for this product. */
async function loadSession(sessionId) {
  const secretKey = Netlify.env.get("STRIPE_SECRET_KEY");
  if (!secretKey) return { error: json(500, { error: "misconfigured" }) };
  let resp;
  try {
    resp = await stripeFetchAny(`${STRIPE_API}/checkout/sessions/${sessionId}?${SESSION_EXPAND}`, {
      headers: { Authorization: `Bearer ${secretKey}` },
    });
  } catch {
    resp = null;
  }
  if (!resp || resp.status === 429 || resp.status >= 500) {
    return { error: json(502, { error: "stripe_unreachable", detail: "Could not reach the payment processor. Try again in a minute." }) };
  }
  if (!resp.ok) {
    return { error: json(403, { error: "session_not_found", detail: "That download link is not valid for this store." }) };
  }
  const session = withAddons(await resp.json());
  if (!orderSettled(session)) return { error: json(403, { error: "not_paid", detail: "This order has not been paid." }) };
  if (await revocationFor(session)) return { error: json(403, { error: "refunded", detail: REVOKED_DETAIL }) };
  if (session.metadata?.product !== PRODUCT_KEY) {
    return { error: json(403, { error: "not_entitled", detail: "This order is for a different product." }) };
  }
  return { session };
}

async function listFiles(sessionId) {
  const store = getStore(FILE_STORE);
  const files = [];
  for (const platform of PLATFORMS) {
    let m;
    try {
      m = await store.get(`${platform.key}.json`, { type: "json" });
    } catch {
      return json(500, { error: "file_unavailable" });
    }
    if (!m || !FILE_RE.test(m.file || "") || !(m.size > 0) || !(m.partSize > 0) || !(m.parts > 0)) continue;
    files.push({
      key: platform.key,
      label: platform.label,
      name: m.file,
      version: m.version,
      size: m.size,
      partSize: m.partSize,
      parts: m.parts,
      url: `/.netlify/functions/rubblefront-download?session_id=${encodeURIComponent(sessionId)}&file=${encodeURIComponent(m.file)}`,
    });
  }
  if (!files.length) {
    return json(404, { error: "file_unavailable", detail: "The files are not available. Contact ben@purplelink.llc." });
  }
  return json(200, { product: PRODUCT_KEY, files });
}

async function servePart(request, file, part) {
  const index = String(Number(part)).padStart(2, "0");
  let res;
  try {
    res = await getStore(FILE_STORE).getWithMetadata(`${file}.part${index}`, { type: "stream" });
  } catch {
    return json(500, { error: "file_unavailable" });
  }
  if (res === null) {
    return json(404, { error: "file_unavailable", detail: "That file is not available. Contact ben@purplelink.llc." });
  }
  // One count per download, not one per part.
  if (Number(part) === 0) await countServed(STATS_STORE, request, "buyer", file, "rubblefront-download");
  return new Response(res.data, {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

export default async (request) => {
  if (request.method !== "GET") return json(405, { error: "method_not_allowed" });

  const url = new URL(request.url);
  const sessionId = url.searchParams.get("session_id") || "";
  if (!/^cs_[A-Za-z0-9_]{10,200}$/.test(sessionId)) return json(400, { error: "bad_session_id" });
  const file = url.searchParams.get("file");
  const part = url.searchParams.get("part");
  if (file !== null && (!FILE_RE.test(file) || !PART_RE.test(part || ""))) return json(400, { error: "bad_request" });

  const { error } = await loadSession(sessionId);
  if (error) return error;
  return file === null ? listFiles(sessionId) : servePart(request, file, part);
};
