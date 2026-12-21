// oura-token and oura-callback: the token function adds the secret, keeps nothing and says nothing in the logs.
import { test, beforeEach, afterEach, mock } from "node:test";
import assert from "node:assert/strict";

const blobs = new Map();
const blobsModule = {
  getStore: () => ({ get: async (k) => blobs.get(k) ?? null, set: async (k, v) => void blobs.set(k, v) }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const { default: token } = await import("../functions/oura-token.mjs");
const { default: callback, config } = await import("../functions/oura-callback.mjs");
const { OURA_REDIRECT_URI } = await import("../lib/oura.mjs");

const VERIFIER = "v".repeat(43);
const realFetch = globalThis.fetch;
const realError = console.error;
let calls, logs, answer;

beforeEach(() => {
  process.env.OURA_CLIENT_ID = "test-client";
  process.env.OURA_CLIENT_SECRET = "test-secret&+=";
  blobs.clear();
  calls = [];
  logs = [];
  answer = () => Response.json({ access_token: "ACCESS", refresh_token: "REFRESH2", expires_in: 86400, token_type: "bearer", extra: "x" });
  globalThis.fetch = async (url, init) => { calls.push({ url: String(url), init, form: new URLSearchParams(init.body) }); return answer(); };
  console.error = (...a) => logs.push(a.join(" "));
});
afterEach(() => {
  globalThis.fetch = realFetch;
  console.error = realError;
  delete process.env.OURA_CLIENT_ID;
  delete process.env.OURA_CLIENT_SECRET;
});

const post = (fields, headers = {}) => token(new Request("https://purplelink.llc/.netlify/functions/oura-token", {
  method: "POST", body: new URLSearchParams(fields), headers: { "x-nf-client-connection-ip": "203.0.113.9", ...headers },
}));
const refresh = { grant_type: "refresh_token", refresh_token: "a&b+c=d" };

test("code exchange: secret and fixed redirect are added, caller's redirect is ignored", async () => {
  const res = await post({ grant_type: "authorization_code", code: "CODE", code_verifier: VERIFIER, redirect_uri: "https://evil.example/" });
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("cache-control"), "no-store");
  assert.deepEqual(await res.json(), { access_token: "ACCESS", refresh_token: "REFRESH2", expires_in: 86400, token_type: "bearer" });
  assert.equal(calls[0].url, "https://api.ouraring.com/oauth/token");
  assert.equal(calls[0].form.get("redirect_uri"), OURA_REDIRECT_URI);
  assert.equal(calls[0].form.get("client_secret"), "test-secret&+=");
  assert.equal(calls[0].form.get("code_verifier"), VERIFIER);
});

test("refresh: reserved characters in the token survive the round trip", async () => {
  assert.equal((await post(refresh)).status, 200);
  assert.equal(calls[0].form.get("refresh_token"), "a&b+c=d");
  assert.equal(calls[0].form.has("redirect_uri"), false);
});

test("bad requests never reach Oura", async () => {
  for (const [fields, error] of [
    [{}, "invalid_request"],
    [{ grant_type: "client_credentials" }, "unsupported_grant_type"],
    [{ grant_type: "authorization_code", code: "CODE" }, "invalid_request"],
    [{ grant_type: "authorization_code", code: "CODE", code_verifier: "short" }, "invalid_request"],
    [{ grant_type: "refresh_token" }, "invalid_request"],
  ]) {
    const res = await post(fields);
    assert.equal(res.status, 400);
    assert.equal((await res.json()).error, error);
  }
  const get = await token(new Request("https://purplelink.llc/.netlify/functions/oura-token"));
  assert.equal(get.status, 405);
  assert.equal(calls.length, 0);
});

test("503 until both env vars are set", async () => {
  delete process.env.OURA_CLIENT_SECRET;
  const res = await post(refresh);
  assert.equal(res.status, 503);
  assert.equal(calls.length, 0);
});

test("only a refused grant is reported as invalid_grant", async () => {
  answer = () => Response.json({ error: "invalid_grant", error_description: "detail" }, { status: 400 });
  let res = await post(refresh);
  assert.equal(res.status, 400);
  assert.deepEqual(await res.json(), { error: "invalid_grant" });
  answer = () => Response.json({ error: "invalid_client" }, { status: 401 });
  res = await post(refresh);
  assert.equal(res.status, 502);
  answer = () => new Response("<html>", { status: 200 });
  assert.equal((await post(refresh)).status, 502);
  answer = () => { throw new Error("socket a&b+c=d"); };
  assert.equal((await post(refresh)).status, 502);
});

test("Oura's rate limit is passed on, and the function has its own", async () => {
  answer = () => new Response("{}", { status: 429, headers: { "retry-after": "30" } });
  const limited = await post(refresh);
  assert.equal(limited.status, 429);
  assert.equal(limited.headers.get("retry-after"), "30");
  for (const key of blobs.keys()) blobs.set(key, "500");
  calls = [];
  assert.equal((await post(refresh)).status, 429);
  assert.equal(calls.length, 0);
});

test("no code, token or secret is logged or stored", async () => {
  for (const a of [
    () => Response.json({ error: "invalid_client", echo: "a&b+c=d" }, { status: 401 }),
    () => { throw new Error("a&b+c=d test-secret&+="); },
    () => Response.json({ access_token: "ACCESS", refresh_token: "REFRESH2" }),
  ]) { answer = a; await post(refresh); }
  const seen = logs.join("\n") + JSON.stringify([...blobs]);
  for (const s of ["a&b+c=d", "test-secret", "ACCESS", "REFRESH2", "203.0.113.9"]) assert.ok(!seen.includes(s), s);
});

test("callback forwards only code, state and error to the app", async () => {
  assert.equal(new URL(OURA_REDIRECT_URI).pathname, config.path);
  let res = await callback(new Request(`${OURA_REDIRECT_URI}?code=a%26b%2Bc&state=S&scope=daily&next=https://evil.example`));
  assert.equal(res.status, 302);
  const to = new URL(res.headers.get("location"));
  assert.equal(to.protocol + "//" + to.host, "haea://oura-callback");
  assert.deepEqual(Object.fromEntries(to.searchParams), { code: "a&b+c", state: "S" });
  assert.equal(res.headers.get("cache-control"), "no-store");
  res = await callback(new Request(`${OURA_REDIRECT_URI}?error=access_denied&state=S`));
  assert.deepEqual(Object.fromEntries(new URL(res.headers.get("location")).searchParams), { error: "access_denied", state: "S" });
  res = await callback(new Request(OURA_REDIRECT_URI, { method: "POST" }));
  assert.equal(res.status, 405);
});
