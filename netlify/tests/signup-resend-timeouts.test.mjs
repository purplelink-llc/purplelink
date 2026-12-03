// Every Resend call in the signup, support and RubbleFront list flows carries a timeout, so a hung Resend ends as the
// function's existing failure path (logged, an error answer) instead of holding the function until it is killed.
// Structural check over the source: each call site already treats a thrown fetch as its failure path.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/signup-resend-timeouts.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const FILES = [
  "functions/checklist-signup.mjs", "functions/newsletter-signup.mjs", "functions/send-to-mac.mjs",
  "functions/support-message.mjs", "functions/undershelf-waitlist.mjs", "lib/rubblefront-list.mjs"
];
// rubblefront-broadcast's batch has its own longer timeout and an Idempotency-Key: rubblefront-broadcast-idempotency.test.mjs.

for (const f of FILES) {
  test(`${f}: every Resend fetch has a timeout signal`, () => {
    const src = readFileSync(join(root, f), "utf8");
    const calls = [...src.matchAll(/await fetch\((RESEND_API_URL|BATCH_URL), \{([\s\S]*?)\}\);/g)];
    assert.ok(calls.length >= 1, "found the Resend call");
    for (const c of calls) assert.match(c[2], /signal: AbortSignal\.timeout\(RESEND_TIMEOUT_MS\)/);
    assert.match(src, /const RESEND_TIMEOUT_MS = 8000;/);
  });
}
