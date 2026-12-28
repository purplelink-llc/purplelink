// RubbleFront pages: the buy page, and the success page script that joins the parts.
//
// Run with: node --test netlify/tests/rubblefront-site.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import vm from "node:vm";

const read = (p) => readFileSync(new URL(`../../${p}`, import.meta.url), "utf8");
const BUY = read("site/rubblefront/index.html");
const SUCCESS = read("site/rubblefront/success/index.html");

test("the buy page sells the rubblefront product and carries the AI disclosure", () => {
  assert.match(BUY, /id="checkout-btn" data-product="rubblefront"/);
  assert.match(BUY, /\$4\.99/);
  assert.ok(BUY.includes("no audio model was used"));
  const hrefs = [...BUY.matchAll(/href="([^"]*)"/g)].map((m) => m[1]);
  assert.ok(hrefs.some((h) => h === "https://rubblefront.com/"), "links the official site");
  assert.ok(hrefs.some((h) => h.startsWith("https://store.steampowered.com/app/5716210/?utm_source=purplelink&amp;")), "links the Steam page");
  assert.ok(existsSync(new URL("../../site/assets/og/cards/site-rubblefront.jpg", import.meta.url)));
  for (const page of [BUY, SUCCESS]) {
    assert.ok(!page.includes(" style="));
    assert.ok(!page.includes("\u2014"));
  }
  assert.match(SUCCESS, /noindex/);
});

async function runSuccess(partBodies) {
  const nodes = [];
  const make = (tag) => {
    const node = {
      tag, children: [], listeners: {}, textContent: "", hidden: false, disabled: false, clicks: 0,
      appendChild(c) { this.children.push(c); return c; },
      addEventListener(t, f) { this.listeners[t] = f; },
      click() { this.clicks++; },
    };
    nodes.push(node);
    return node;
  };
  const box = make("div");
  const file = { key: "windows", label: "Windows (64-bit)", name: "RubbleFront-0.6.1-windows.zip", version: "0.6.1", size: 10, partSize: 4, parts: 3, url: "/dl?file=w" };
  const saved = [];
  const queue = partBodies.slice();
  const context = {
    document: { getElementById: () => box, createElement: make },
    location: { search: "?session_id=cs_test_abcdefghij1234" },
    URLSearchParams, Blob,
    URL: { createObjectURL: (b) => { saved.push(b); return "blob:x"; } },
    fetch: async (url) => (url.includes("&part=") ? new Response(queue.shift() ?? "") : new Response(JSON.stringify({ files: [file] }))),
  };
  vm.runInNewContext(read("site/rubblefront/success.js"), context);
  await new Promise((r) => setTimeout(r, 20));
  const button = nodes.find((n) => n.tag === "button");
  await button.listeners.click();
  return { saved, link: nodes.find((n) => n.tag === "a"), status: nodes.filter((n) => n.tag === "p").at(-1) };
}

test("the parts are joined and offered as one file", async () => {
  const { saved, link } = await runSuccess(["0123", "4567", "89"]);
  assert.equal(await saved[0].text(), "0123456789");
  assert.equal(link.download, "RubbleFront-0.6.1-windows.zip");
  assert.equal(link.clicks, 1);
});

test("a short part is retried", async () => {
  const { saved } = await runSuccess(["0123", "45", "4567", "89"]);
  assert.equal(await saved[0].text(), "0123456789");
});

test("a file that stays short is never offered", async () => {
  const { saved, link, status } = await runSuccess(["0123", "45", "45", "45"]);
  assert.equal(saved.length, 0);
  assert.equal(link.clicks, 0);
  assert.match(status.textContent, /did not finish/);
});
