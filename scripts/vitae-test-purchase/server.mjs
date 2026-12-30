// The Vitae purchase path on this Mac: the real site files and the real checkout, stripe-webhook and vitae-license functions,
// with Stripe in TEST mode. Started by run.py. Nothing live is touched:
//   - it refuses any Stripe key that is not a test key;
//   - Netlify Blobs are a Map in memory, email is recorded instead of sent, and every other outside call is refused and listed;
//   - license keys are signed with a key pair made for this run, so they do not unlock a shipped Vitae.
// Run with: node --experimental-test-module-mocks server.mjs   (prints one JSON line with its port and the public key)

import { execFileSync } from "node:child_process";
import { createHmac, generateKeyPairSync, randomBytes, verify } from "node:crypto";
import { readFile, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { mock } from "node:test";

const ROOT = fileURLToPath(new URL("../../site/", import.meta.url));
let key = "";
try {
  key = execFileSync("security", ["find-generic-password", "-a", "purplelink", "-s", "stripe-test-secret", "-w"],
    { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
} catch { /* reported below */ }
if (!/^(sk|rk)_test_/.test(key)) {
  console.error("No Stripe TEST key in the keychain (service stripe-test-secret), or it is not a test key. Nothing was sent.");
  process.exit(2);
}

const blobs = new Map();
const getStore = (o) => {
  const name = typeof o === "string" ? o : o.name;
  const at = (k) => `${name}/${k}`;
  const parse = (v, type) => (v === undefined ? null : type === "json" ? JSON.parse(v) : v);
  return {
    get: async (k, opt) => parse(blobs.get(at(k)), opt?.type || opt),
    getWithMetadata: async (k, opt) => (blobs.has(at(k)) ? { data: parse(blobs.get(at(k)), opt?.type), metadata: {}, etag: "e" } : null),
    getMetadata: async (k) => (blobs.has(at(k)) ? { metadata: {}, etag: "e" } : null),
    set: async (k, v, opt) => { if (opt?.onlyIfNew && blobs.has(at(k))) return { modified: false }; blobs.set(at(k), v); return { modified: true }; },
    setJSON: async (k, v, opt) => { if (opt?.onlyIfNew && blobs.has(at(k))) return { modified: false }; blobs.set(at(k), JSON.stringify(v)); return { modified: true }; },
    delete: async (k) => { blobs.delete(at(k)); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...blobs.keys()].filter((k) => k.startsWith(at(prefix))).map((k) => ({ key: k.slice(name.length + 1) })), directories: [] }),
  };
};
const blobsModule = { getStore };
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const { publicKey, privateKey } = generateKeyPairSync("ed25519");
const whsec = `whsec_${randomBytes(24).toString("hex")}`;
const env = {
  // As on the live site: new sessions go to the new account, with Managed Payments on for every app.
  STRIPE_SECRET_KEY: key, STRIPE_SECRET_KEY_NEW: key, STRIPE_NEW_ACCOUNT: "on", STRIPE_MANAGED_PAYMENTS: "all",
  STRIPE_WEBHOOK_SECRET: `whsec_${randomBytes(24).toString("hex")}`, STRIPE_WEBHOOK_SECRET_NEW: whsec,
  BACKEND_WEBHOOK_SECRET: randomBytes(16).toString("hex"),
  RESEND_API_KEY: "re_not_a_key",
  ALERT_EMAIL_TO: "operator@example.com",
  VITAE_LICENSE_PRIVATE_KEY: privateKey.export({ type: "pkcs8", format: "pem" }),
};
globalThis.Netlify = { env: { get: (k) => env[k] } };

const mails = [], refused = [], failed = [], started = Math.floor(Date.now() / 1000) - 5;
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, opts = {}) => {
  const u = new URL(typeof url === "string" ? url : url.url || String(url));
  if (u.origin === "https://api.stripe.com") {
    // Only this run's test key may travel, whichever key a function thinks it is using.
    if (new Headers(opts.headers).get("authorization") !== `Bearer ${key}`) { failed.push("a Stripe call without this run's test key"); throw new Error("refused: not this run's Stripe test key"); }
    return realFetch(url, { ...opts, redirect: "error" });
  }
  if (u.hostname === "api.resend.com") { mails.push(JSON.parse(opts.body)); return Response.json({ id: `mail_${mails.length}` }); }
  refused.push(`${opts.method || "GET"} ${u.origin}${u.pathname}`);
  return Response.json({}, { status: 503 });
};

const functions = {
  checkout: (await import("../../netlify/functions/checkout.mjs")).default,
  "vitae-license": (await import("../../netlify/functions/vitae-license.mjs")).default,
  "stripe-webhook": (await import("../../netlify/functions/stripe-webhook.mjs")).default,
};
async function call(name, request) {
  const pending = [];
  const res = await functions[name](request, { waitUntil: (p) => pending.push(p) });
  for (const r of await Promise.allSettled(pending)) if (r.status === "rejected") failed.push(`${name}: ${r.reason?.message || r.reason}`);
  return res;
}
const stripe = async (path, params) => {
  const r = await realFetch(`https://api.stripe.com/v1/${path}`, {
    method: params ? "POST" : "GET", headers: { Authorization: `Bearer ${key}` }, ...(params ? { body: new URLSearchParams(params) } : {}) });
  const body = await r.json();
  if (!r.ok) throw new Error(`Stripe ${r.status}: ${body.error?.message}`);
  if (body.livemode === true) throw new Error("Stripe answered in live mode");
  return body;
};

/** Finds Stripe's own event for an object and posts it, signed, to the real webhook function. */
async function deliver(type, match) {
  for (let i = 0; i < 20; i++) {
    const { data } = await stripe(`events?limit=100&created[gte]=${started}&type=${encodeURIComponent(type)}`);
    const event = data.find((e) => match(e.data.object));
    if (event) {
      const body = JSON.stringify(event), t = Math.floor(Date.now() / 1000);
      const v1 = createHmac("sha256", whsec).update(`${t}.${body}`).digest("hex");
      const res = await call("stripe-webhook", new Request("https://purplelink.llc/.netlify/functions/stripe-webhook",
        { method: "POST", headers: { "stripe-signature": `t=${t},v1=${v1}` }, body }));
      return { http: res.status, ...(await res.json()) };
    }
    await new Promise((done) => setTimeout(done, 1000));
  }
  throw new Error(`Stripe has no ${type} event for this order`);
}

const control = {
  session: async ({ id }) => { const s = await stripe(`checkout/sessions/${id}`); return { status: s.status, payment_status: s.payment_status, amount_total: s.amount_total, amount_subtotal: s.amount_subtotal, amount_tax: s.total_details?.amount_tax ?? 0, currency: s.currency, livemode: s.livemode, payment_intent: s.payment_intent, product: s.metadata?.product }; },
  completed: ({ id }) => deliver("checkout.session.completed", (o) => o.id === id),
  refund: async ({ payment_intent }) => { const r = await stripe("refunds", { payment_intent }); return { status: r.status, amount: r.amount }; },
  refunded: ({ payment_intent }) => deliver("charge.refunded", (o) => o.payment_intent === payment_intent),
  // The app's own rules (PlusStore.verify): signature, product, version, expiry.
  check: async ({ key: k }) => {
    const m = /^VP2-([\w-]+)\.([\w-]+)$/.exec(k || "");
    if (!m || !verify(null, Buffer.from(m[1], "base64url"), publicKey, Buffer.from(m[2], "base64url"))) return { ok: false };
    const p = JSON.parse(Buffer.from(m[1], "base64url"));
    return { ok: p.p === "vitae-plus" && p.v === 2 && p.exp > Date.now() / 1000 + 50 * 365 * 86400, id: p.id, plan: p.plan };
  },
  state: async () => ({ mails, refused, failed }),
};

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".woff2": "font/woff2", ".avif": "image/avif", ".jpg": "image/jpeg" };
const server = createServer(async (req, out) => {
  try {
    const chunks = []; for await (const c of req) chunks.push(c);
    const url = new URL(req.url, "https://purplelink.llc");
    const body = Buffer.concat(chunks);
    if (url.pathname.startsWith("/__control/")) {
      const answer = await control[url.pathname.slice(11)](body.length ? JSON.parse(body) : {});
      out.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(answer)); return;
    }
    const fn = /^\/\.netlify\/functions\/([a-z-]+)/.exec(url.pathname)?.[1];
    if (fn) {
      if (!functions[fn]) { out.writeHead(204).end(); return; }   // analytics and the like: accepted, not run
      const headers = new Headers({ "x-nf-client-connection-ip": "203.0.113.50" });
      for (const h of ["content-type", "origin", "user-agent", "accept-language"]) if (req.headers[h]) headers.set(h, req.headers[h]);
      const res = await call(fn, new Request(url, { method: req.method, headers, ...(body.length ? { body } : {}) }));
      out.writeHead(res.status, Object.fromEntries(res.headers)).end(Buffer.from(await res.arrayBuffer())); return;
    }
    let file = join(ROOT, normalize(decodeURIComponent(url.pathname)));
    if (!file.startsWith(ROOT)) { out.writeHead(403).end(); return; }
    if ((await stat(file).catch(() => null))?.isDirectory()) file = join(file, "index.html");
    const data = await readFile(file).catch(() => null);
    if (!data) { out.writeHead(404).end("not found"); return; }
    out.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" }).end(data);
  } catch (err) {
    out.writeHead(500, { "content-type": "application/json" }).end(JSON.stringify({ harness_error: String(err?.message || err) }));
  }
});
server.listen(0, "127.0.0.1", () => console.log(JSON.stringify({
  port: server.address().port, publicKey: publicKey.export({ type: "spki", format: "der" }).subarray(-32).toString("base64") })));
