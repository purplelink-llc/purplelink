// When the appcast cannot be read, the trial doors answer 503 "try again" (Retry-After) instead of crashing or
// handing out a beta as the newest release. A missing appcast still serves the newest DMG, as before.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/release-pick-doors.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
let appcastThrows = false;
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => {
      if (k === "appcast.xml" && appcastThrows) throw new Error("blobs 503");
      return stores.get(`${name}/${k}`) ?? null;
    },
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
    list: async () => ({ blobs: [...stores.keys()].filter((k) => k.startsWith(`${name}/`)).map((k) => ({ key: k.slice(name.length + 1) })) }),
    getWithMetadata: async (k) => (stores.has(`${name}/${k}`) ? { data: new Response(`bytes:${k}`).body, metadata: { size: 9 } } : null),
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }
globalThis.Netlify = { env: { get: () => "" } };

const DOORS = [
  ["moderntex", "moderntex-files", "ModernTex"],
  ["outbound-veil", "outbound-veil-files", "OutboundVeil"],
  ["legroom", "legroom-files", "Legroom"],
];

beforeEach(() => { stores.clear(); appcastThrows = false; });

for (const [fn, storeName, prefix] of DOORS) {
  const trial = async () => {
    const handler = (await import(`../functions/${fn}-download.mjs`)).default;
    return handler(new Request(`https://purplelink.llc/.netlify/functions/${fn}-download?trial=1`, {
      headers: { "x-nf-client-connection-ip": "198.51.100.9" },
    }), {});
  };

  const seed = () => {
    stores.set(`${storeName}/${prefix}-2.0.0.dmg`, "x"); // a beta in the real feed
    stores.set(`${storeName}/${prefix}-1.9.0.dmg`, "x");
  };

  test(`${fn}: appcast unreadable -> 503 try-again with Retry-After, no DMG (not the beta)`, async () => {
    seed();
    appcastThrows = true;
    const origErr = console.error; console.error = () => {};
    let res;
    try { res = await trial(); } finally { console.error = origErr; }
    assert.equal(res.status, 503, await res.clone().text());
    assert.equal(res.headers.get("retry-after"), "60");
    assert.equal(res.headers.get("content-disposition"), null);
  });

  test(`${fn}: appcast readable -> the beta stays out and the release is served`, async () => {
    seed();
    stores.set(`${storeName}/appcast.xml`,
      `<rss><channel><item><enclosure url="https://x/?update=${prefix}-2.0.0.dmg"/><sparkle:channel>beta</sparkle:channel></item>` +
      `<item><enclosure url="https://x/?update=${prefix}-1.9.0.dmg"/></item></channel></rss>`);
    const res = await trial();
    assert.equal(res.status, 200);
    assert.match(res.headers.get("content-disposition"), new RegExp(`${prefix}-1\\.9\\.0\\.dmg`));
  });
}
