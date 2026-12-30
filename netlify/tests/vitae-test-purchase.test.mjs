// The guard and the event search of scripts/vitae-test-purchase (a Stripe test-mode purchase run). No key, no network.
//
// Run with: node --test netlify/tests/vitae-test-purchase.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { findEvent, stripeOnly } from "../../scripts/vitae-test-purchase/stripe-test.mjs";

const auth = (k) => ({ headers: { Authorization: `Bearer ${k}` } });

test("only this run's test key reaches Stripe, and only at api.stripe.com", async () => {
  const sent = [];
  const go = stripeOnly("sk_test_mine", async (url) => { sent.push(url); return Response.json({}); });
  await assert.rejects(go("https://api.stripe.com/v1/x", auth("sk_test_other")), /not this run's/);
  await assert.rejects(go("https://api.stripe.com/v1/x"), /not this run's/);
  await assert.rejects(go("https://api.stripe.com.example.com/v1/x", auth("sk_test_mine")), /not api\.stripe\.com/);
  assert.deepEqual(sent, []);
  await go("https://api.stripe.com/v1/x", auth("sk_test_mine"));
  assert.equal(sent.length, 1);
  assert.throws(() => stripeOnly("sk_other_x", fetch), /not a Stripe test key/);
});

test("a redirect is an error and its destination is never asked", async () => {
  let reached = 0;
  const server = createServer((req, res) => {
    if (req.url === "/elsewhere") { reached++; res.end("{}"); } else res.writeHead(302, { location: "/elsewhere" }).end();
  });
  await new Promise((up) => server.listen(0, "127.0.0.1", up));
  try {
    const go = stripeOnly("sk_test_mine", (url, opts) => fetch(`http://127.0.0.1:${server.address().port}/`, opts));
    await assert.rejects(go("https://api.stripe.com/v1/x", auth("sk_test_mine")));
    assert.equal(reached, 0);
  } finally { server.close(); }
});

test("an event past the first page is found, and a missing one ends the search", async () => {
  const all = Array.from({ length: 101 }, (_, i) => ({ id: `evt_${i}`, data: { object: { id: `cs_${i}` } } }));
  let asked = 0;
  const stripe = async (path) => {
    asked++;
    const from = all.findIndex((e) => e.id === new URLSearchParams(path.split("?")[1]).get("starting_after")) + 1;
    return { data: all.slice(from, from + 100), has_more: from + 100 < all.length };
  };
  assert.equal((await findEvent(stripe, "type=x", (o) => o.id === "cs_100"))?.id, "evt_100");
  assert.equal(asked, 2);
  assert.equal(await findEvent(stripe, "type=x", (o) => o.id === "cs_none"), null);
  assert.equal(asked, 4);
});
