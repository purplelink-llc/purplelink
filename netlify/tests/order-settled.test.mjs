import { test } from "node:test";
import assert from "node:assert/strict";
import { orderSettled } from "../lib/order-settled.mjs";

test("a paid order is settled", () => {
  assert.equal(orderSettled({ payment_status: "paid", mode: "payment", amount_total: 2499 }), true);
});

test("a 100%-off one-time order ($0, no_payment_required) is settled", () => {
  assert.equal(orderSettled({ payment_status: "no_payment_required", mode: "payment", status: "complete", amount_total: 0 }), true);
});

test("unpaid, open, non-zero, or a subscription trial is not", () => {
  assert.equal(orderSettled({ payment_status: "unpaid", mode: "payment", amount_total: 2499 }), false);
  assert.equal(orderSettled({ payment_status: "no_payment_required", mode: "payment", status: "open", amount_total: 0 }), false);
  assert.equal(orderSettled({ payment_status: "no_payment_required", mode: "payment", status: "complete", amount_total: 999 }), false);
  assert.equal(orderSettled({ payment_status: "no_payment_required", mode: "subscription", status: "complete", amount_total: 0 }), false);
  assert.equal(orderSettled(null), false);
});
