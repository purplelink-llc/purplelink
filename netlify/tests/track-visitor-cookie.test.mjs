// The visitor cookie and consent (netlify/lib/visitor-cookie.mjs, track.mjs, consent.mjs, owner-mark.mjs): who gets pl_vid,
// that the first event carries the id minted for it, consent first for the EEA, UK, Switzerland and an unknown country, GPC
// and DNT mean no cookie, decline and withdraw expire it, every event records cs, and the owner's browser is not counted.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/track-visitor-cookie.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    setJSON: async (k, v) => { stores.set(`${name}/${k}`, structuredClone(v)); },
    list: async ({ prefix = "" } = {}) => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/${prefix}`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
const env = { PL_OWNER_TOKEN: "owner-token-0123456789abcdef" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: track } = await import("../functions/track.mjs");
const { default: consent } = await import("../functions/consent.mjs");
const { default: ownerMark } = await import("../functions/owner-mark.mjs");
const { needsConsent } = await import("../lib/visitor-cookie.mjs");

let n = 0;
const geo = (c) => ({ geo: { country: { code: c } } });
const post = (body, { cookie, headers = {}, country = "US" } = {}) => track(new Request("https://purplelink.llc/.netlify/functions/track", {
  method: "POST", headers: { "user-agent": "Mozilla/5.0 (Macintosh)", "x-nf-client-connection-ip": `198.51.100.${++n % 250}`, ...(cookie ? { cookie } : {}), ...headers }, body: JSON.stringify(body),
}), country === null ? {} : geo(country));
const pv = (h = "purplelink.llc") => ({ t: "pageview", p: "/", h });
const events = () => [...stores.entries()].filter(([k]) => k.startsWith("analytics/ev/")).map(([, v]) => v);
const setCookies = (res) => res.headers.getSetCookie();
const VID = "0123456789abcdef0123456789abcdef";
beforeEach(() => { stores.clear(); n = 0; });

test("outside the consent area: the first event mints the id, carries it, and sets the cookie", async () => {
  const res = await post(pv());
  assert.equal(res.status, 204);
  const [c] = setCookies(res);
  assert.match(c, /^pl_vid=[0-9a-f]{32}; Path=\/; Max-Age=15552000; HttpOnly; Secure; SameSite=Lax$/);
  const [rec] = events();
  assert.equal(rec.cs, "implied");
  assert.equal(rec.cid, c.slice(7, 39));
  assert.ok(rec.vid, "the daily hash is still there");
});

test("a returning visitor keeps their id and no new cookie is set", async () => {
  const res = await post(pv(), { cookie: `pl_vid=${VID}` });
  assert.deepEqual(setCookies(res), []);
  assert.equal(events()[0].cid, VID);
});

test("the hello request gets the state and the prompt flag", async () => {
  const res = await post(pv(), { headers: { "x-pl-hello": "1" }, country: "DE" });
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { cs: "none", prompt: true });
  const ok = await post(pv(), { headers: { "x-pl-hello": "1" }, country: "US" });
  assert.deepEqual(await ok.json(), { cs: "implied", prompt: false });
});

test("EEA, UK, Switzerland and an unknown country get no cookie before a choice (fail closed)", async () => {
  for (const country of ["DE", "FR", "NO", "IS", "LI", "GB", "CH", "", null]) {
    stores.clear();
    const res = await post(pv(), { country });
    assert.deepEqual(setCookies(res), [], `cookie set for ${country}`);
    const [rec] = events();
    assert.equal(rec.cs, "none", String(country));
    assert.equal(rec.cid, undefined);
    assert.ok(rec.vid, "the daily count is kept");
  }
  assert.equal(needsConsent(""), true);
  assert.equal(needsConsent("US"), false);
});

test("with consent in the EEA the cookie is set and used; a stale cookie without consent is expired, not used", async () => {
  const res = await post(pv(), { cookie: "pl_consent=1", country: "DE" });
  assert.match(setCookies(res)[0], /^pl_vid=[0-9a-f]{32}/);
  assert.equal(events()[0].cs, "granted");
  stores.clear();
  const stale = await post(pv(), { cookie: `pl_vid=${VID}`, country: "DE" });
  assert.match(setCookies(stale)[0], /^pl_vid=; .*Max-Age=0/);
  assert.equal(events()[0].cid, undefined);
});

test("Global Privacy Control: no cookie, an existing one is expired, the event is still counted as gpc", async () => {
  const res = await post(pv(), { headers: { "sec-gpc": "1" }, cookie: `pl_vid=${VID}` });
  assert.match(setCookies(res)[0], /^pl_vid=; .*Max-Age=0/);
  assert.equal(events()[0].cs, "gpc");
  assert.equal(events()[0].cid, undefined);
});

test("Do Not Track: nothing recorded and no cookie", async () => {
  const res = await post(pv(), { headers: { dnt: "1" } });
  assert.equal(res.status, 204);
  assert.deepEqual(setCookies(res), []);
  assert.equal(events().length, 0);
});

test("a declined choice: no cookie and an existing one expired", async () => {
  const res = await post(pv(), { cookie: `pl_consent=0; pl_vid=${VID}` });
  assert.match(setCookies(res)[0], /^pl_vid=; .*Max-Age=0/);
  assert.equal(events()[0].cs, "declined");
});

test("an external site posting here never gets a cookie and is marked na", async () => {
  const res = await post(pv("rubblefront.com"));
  assert.deepEqual(setCookies(res), []);
  assert.equal(events()[0].cs, "na");
  assert.equal(events()[0].cid, undefined);
});

test("the owner's browser is not counted", async () => {
  const res = await post(pv(), { cookie: "pl_owner=1" });
  assert.equal(res.status, 204);
  assert.equal(events().length, 0);
});

test("app events carry no cookie and no cs", async () => {
  const res = await post({ t: "app_first_launch", m: "modernpaper:1.3.0", h: "app" });
  assert.deepEqual(setCookies(res), []);
  assert.equal(events()[0].cs, undefined);
});

const consentReq = (choice, headers = {}) => consent(new Request("https://purplelink.llc/.netlify/functions/consent", {
  method: "POST", headers: { origin: "https://purplelink.llc", ...headers }, body: JSON.stringify({ choice }),
}));

test("consent: allow sets pl_consent=1 and mints pl_vid; decline sets pl_consent=0 and expires pl_vid; both HttpOnly, Secure", async () => {
  const a = await consentReq("allow");
  const ac = a.headers.getSetCookie();
  assert.match(ac[0], /^pl_consent=1; .*HttpOnly; Secure; SameSite=Lax/);
  assert.match(ac[1], /^pl_vid=[0-9a-f]{32}; /);
  assert.equal((await a.json()).cs, "granted");
  const d = await consentReq("decline", { cookie: `pl_vid=${VID}` });
  const dc = d.headers.getSetCookie();
  assert.match(dc[0], /^pl_consent=0; /);
  assert.match(dc[1], /^pl_vid=; .*Max-Age=0/);
});

test("consent: GPC or DNT sets nothing; a foreign origin, a bad choice and a GET are refused", async () => {
  assert.deepEqual((await consentReq("allow", { "sec-gpc": "1" })).headers.getSetCookie(), []);
  assert.deepEqual((await consentReq("allow", { dnt: "1" })).headers.getSetCookie(), []);
  assert.equal((await consentReq("allow", { origin: "https://evil.example" })).status, 403);
  assert.equal((await consentReq("maybe")).status, 400);
  assert.equal((await consent(new Request("https://purplelink.llc/.netlify/functions/consent"))).status, 405);
});

test("owner-mark: the right token sets the cookie, off clears it, a wrong or unset token does nothing", async () => {
  const mk = (q) => ownerMark(new Request(`https://purplelink.llc/.netlify/functions/owner-mark?${q}`));
  const on = await mk("t=owner-token-0123456789abcdef");
  assert.match(on.headers.getSetCookie()[0], /^pl_owner=1; .*HttpOnly/);
  assert.match((await mk("t=owner-token-0123456789abcdef&off=1")).headers.getSetCookie()[0], /Max-Age=0/);
  assert.equal((await mk("t=wrong")).status, 404);
  env.PL_OWNER_TOKEN = "";
  assert.equal((await mk("t=")).status, 404);
  env.PL_OWNER_TOKEN = "owner-token-0123456789abcdef";
});

test("the trial cookie pl_attr is expired where the label may not be kept, and left alone elsewhere", async () => {
  const cookie = "pl_attr=v2~paid:reddit~~~2026-12-01";
  const gone = async (opts) => setCookies(await post(pv(), opts)).some((c) => /^pl_attr=; .*Max-Age=0/.test(c));
  assert.equal(await gone({ cookie, headers: { "sec-gpc": "1" } }), true);
  assert.equal(await gone({ cookie, country: "DE" }), true);
  assert.equal(await gone({ cookie, country: null }), true);
  assert.equal(await gone({ cookie: "pl_consent=0; " + cookie }), true);
  assert.equal(await gone({ cookie: "pl_consent=1; " + cookie, country: "DE" }), false);
  assert.equal(await gone({ cookie }), false);
});

test("the channel label is recorded except under Global Privacy Control or a declined choice", async () => {
  const labelled = async (opts) => { stores.clear(); await post({ ...pv(), ft: "newsletter", fc: "tag-1" }, opts); const [r] = events(); return [r.ft, r.fc]; };
  assert.deepEqual(await labelled({}), ["newsletter", "tag-1"]);
  assert.deepEqual(await labelled({ headers: { "sec-gpc": "1" } }), [undefined, undefined]);
  assert.deepEqual(await labelled({ cookie: "pl_consent=0" }), [undefined, undefined]);
});

test("consent: Decline expires the trial cookie, and so does Global Privacy Control", async () => {
  const ask = (choice, headers = {}) => consent(new Request("https://purplelink.llc/.netlify/functions/consent", {
    method: "POST", headers: { origin: "https://purplelink.llc", "content-type": "application/json", cookie: "pl_attr=v2~paid:reddit~~~2026-12-01", ...headers }, body: JSON.stringify({ choice }) }), geo("DE"));
  for (const res of [await ask("decline"), await ask("allow", { "sec-gpc": "1" })]) assert.ok(setCookies(res).some((c) => /^pl_attr=; .*Max-Age=0/.test(c)));
});
