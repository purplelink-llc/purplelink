// arxiv-lookup.mjs: one request is capped by AbortSignal.timeout, a 503/429 from arXiv is retried once when
// Retry-After is at most 2 s and the 9 s budget allows, and everything that means "arXiv is busy" comes back
// as 503 {error:"arxiv_unavailable"} (the citation generator shows "arXiv is busy, try again in a minute").
// fetch and the clock are stubbed, so nothing reaches arXiv and nothing sleeps.
//
// Run with: node --test netlify/tests/arxiv-lookup.test.mjs

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import handler, { timing, FETCH_TIMEOUT_MS, BUDGET_MS } from "../functions/arxiv-lookup.mjs";

const XML = '<?xml version="1.0"?><feed><entry><id>http://arxiv.org/abs/1706.03762v7</id></entry></feed>';
let clock, slept, calls, script;

beforeEach(() => {
  clock = 0;
  slept = [];
  calls = [];
  script = [];
  timing.now = () => clock;
  timing.sleep = async (ms) => { slept.push(ms); clock += ms; };
  globalThis.fetch = async (url, opts) => {
    calls.push({ url, opts });
    const step = script.shift();
    if (!step) throw new Error("unexpected extra fetch");
    if (step.elapse) clock += step.elapse;
    if (step.throw) throw step.throw;
    const resp = new Response(step.body ?? "", { status: step.status, headers: step.headers || {} });
    if (step.bodyThrows) resp.text = async () => { throw step.bodyThrows; };
    return resp;
  };
});

const get = (id = "1706.03762") => handler(new Request(`https://purplelink.llc/.netlify/functions/arxiv-lookup?id=${id}`));
const busy = async (resp) => {
  assert.equal(resp.status, 503);
  assert.equal((await resp.json()).error, "arxiv_unavailable");
};

test("success passes the Atom XML through unchanged, one request, with a timeout signal", async () => {
  script = [{ status: 200, body: XML }];
  const resp = await get();
  assert.equal(resp.status, 200);
  assert.equal(await resp.text(), XML);
  assert.equal(calls.length, 1);
  assert.ok(calls[0].opts?.signal instanceof AbortSignal, "fetch must carry an abort signal");
  assert.equal(calls[0].url, "https://export.arxiv.org/api/query?id_list=1706.03762&max_results=1");
});

test("503 with Retry-After 1 is retried once and the second answer is returned", async () => {
  script = [{ status: 503, headers: { "retry-after": "1" } }, { status: 200, body: XML }];
  const resp = await get();
  assert.equal(resp.status, 200);
  assert.equal(await resp.text(), XML);
  assert.equal(calls.length, 2);
  assert.deepEqual(slept, [1000]);
});

test("429 without Retry-After waits 1 s and retries", async () => {
  script = [{ status: 429 }, { status: 200, body: XML }];
  assert.equal((await get()).status, 200);
  assert.deepEqual(slept, [1000]);
});

test("two 503s in a row: arxiv_unavailable, no third request", async () => {
  script = [{ status: 503, headers: { "retry-after": "1" } }, { status: 503, headers: { "retry-after": "1" } }];
  await busy(await get());
  assert.equal(calls.length, 2);
});

test("Retry-After above 2 s is not waited out: arxiv_unavailable at once", async () => {
  script = [{ status: 503, headers: { "retry-after": "5" } }];
  await busy(await get());
  assert.equal(calls.length, 1);
  assert.deepEqual(slept, []);
});

test("no retry when the budget can't fit a wait plus another request", async () => {
  script = [{ status: 503, elapse: BUDGET_MS - 2500, headers: { "retry-after": "1" } }];
  await busy(await get());
  assert.equal(calls.length, 1);
});

test("a timeout reads as arxiv_unavailable, not a crash or a 502", async () => {
  const err = new Error("The operation was aborted due to timeout");
  err.name = "TimeoutError";
  script = [{ throw: err, elapse: FETCH_TIMEOUT_MS }];
  await busy(await get());
});

test("a body that stalls past the timeout reads as arxiv_unavailable", async () => {
  const err = new Error("The operation was aborted due to timeout");
  err.name = "TimeoutError";
  script = [{ status: 200, bodyThrows: err }];
  await busy(await get());
});

test("a network failure stays 502 arxiv_unreachable", async () => {
  script = [{ throw: new TypeError("fetch failed") }];
  const resp = await get();
  assert.equal(resp.status, 502);
  assert.equal((await resp.json()).error, "arxiv_unreachable");
});

test("other upstream errors pass through as arxiv_error without a retry", async () => {
  script = [{ status: 500 }];
  const resp = await get();
  assert.equal(resp.status, 500);
  assert.deepEqual(await resp.json(), { error: "arxiv_error", status: 500 });
  assert.equal(calls.length, 1);
});

test("bad ids and methods are refused before any request", async () => {
  assert.equal((await get("not-an-id")).status, 400);
  assert.equal((await handler(new Request("https://x/?id=1706.03762", { method: "POST" }))).status, 405);
  assert.equal(calls.length, 0);
});

test("the citation generator shows the busy message for a 503", async () => {
  const { readFileSync } = await import("node:fs");
  const html = readFileSync(new URL("../../site/tools/citation-generator/index.html", import.meta.url), "utf8");
  // The lookups live in cite-core.js, shared with the PDF Citation Generator; the page shows the message.
  const core = readFileSync(new URL("../../site/tools/citation-generator/cite-core.js", import.meta.url), "utf8");
  assert.match(core, /r\.status === 503\) throw \{ kind: "busy" \}/);
  assert.match(html, /<script src="\/tools\/citation-generator\/cite-core\.js(\?v=[^"]*)?"><\/script>/);
  assert.match(html, /err\.kind === "busy"\) \{\s*setStatus\("arXiv is busy, try again in a minute\."\)/);
});
