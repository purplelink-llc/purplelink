// The free garden book: a PDF, an EPUB and the controller program streamed from the garden-files Blobs store, counted in
// garden-stats. Netlify Blobs is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/garden-download.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const stores = new Map();
const blobsModule = {
  getStore: (name) => ({
    get: async (k) => stores.get(`${name}/${k}`) ?? null,
    getWithMetadata: async (k) => {
      const v = stores.get(`${name}/${k}`);
      return v === undefined ? null : { data: new Blob([v]).stream(), metadata: { size: Buffer.byteLength(v) } };
    },
    set: async (k, v) => { stores.set(`${name}/${k}`, v); },
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const handler = (await import("../functions/garden-download.mjs")).default;
const PDF = "/garden/files/the-self-running-garden.pdf";
const BROWSER = { "user-agent": "Mozilla/5.0 (Macintosh) Safari/605.1.15" };
const call = (path, method = "GET", headers = BROWSER) =>
  handler(new Request(`https://purplelink.llc${path}`, { method, headers }), {});
const count = () => stores.get("garden-stats/downloads:the-self-running-garden.pdf");

beforeEach(() => {
  stores.clear();
  stores.set("garden-files/the-self-running-garden.pdf", "pdfbytes");
  stores.set("garden-files/the-self-running-garden.epub", "epubbytes!");
  stores.set("garden-files/garden-brain.yaml", "esphome:");
  stores.set("garden-files/secret.txt", "nope");
});

test("the book is a PDF attachment that search engines are told to skip", async () => {
  const res = await call(PDF);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "application/pdf");
  assert.equal(res.headers.get("content-length"), "8");
  assert.equal(res.headers.get("x-robots-tag"), "noindex");
  assert.match(res.headers.get("content-disposition"), /^attachment; filename="the-self-running-garden\.pdf"$/);
  assert.equal(await res.text(), "pdfbytes");
});

test("the EPUB is an attachment with the EPUB type and its own count", async () => {
  const res = await call("/garden/files/the-self-running-garden.epub");
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "application/epub+zip");
  assert.match(res.headers.get("content-disposition"), /filename="the-self-running-garden\.epub"$/);
  assert.equal(await res.text(), "epubbytes!");
  assert.equal(stores.get("garden-stats/downloads:the-self-running-garden.epub"), "1");
  assert.equal(count(), undefined);
});

test("the rewrite's ?file= form serves the controller program", async () => {
  const res = await call("/.netlify/functions/garden-download?file=garden-brain.yaml");
  assert.equal(res.status, 200);
  assert.equal(await res.text(), "esphome:");
});

test("any other name is 404", async () => {
  for (const p of ["/garden/files/secret.txt", "/garden/files/constructor", "/garden/files/..%2Fsecret.txt", "/garden/files/%zz"]) {
    assert.equal((await call(p)).status, 404, p);
  }
});

test("browsers are counted; crawlers and HEAD are not; other methods are refused", async () => {
  await call(PDF);
  await call(PDF);
  await call(PDF, "HEAD");
  await call(PDF, "GET", { "user-agent": "Googlebot/2.1" });
  assert.equal(count(), "2");
  assert.equal((await call(PDF, "POST")).status, 405);
});
