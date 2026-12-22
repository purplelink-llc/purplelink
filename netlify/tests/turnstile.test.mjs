import { test, afterEach, mock } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { humanOk, SITE_KEY } from "../lib/turnstile.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const read = (p) => readFileSync(join(ROOT, p), "utf8");
const KEY = "test-site-key";
const opts = { action: "support", siteKey: KEY, ip: "203.0.113.9" };
const answer = (body, status = 200) => mock.method(globalThis, "fetch", async () => new Response(JSON.stringify(body), { status }));
const good = { success: true, hostname: "purplelink.llc", action: "support" };

afterEach(() => { mock.restoreAll(); delete process.env.TURNSTILE_SECRET_KEY; });

test("off, with no call to Cloudflare, unless the secret and the site key are both there", async () => {
  const f = answer(good);
  assert.equal(await humanOk("", opts), true);
  process.env.TURNSTILE_SECRET_KEY = "s";
  assert.equal(await humanOk("", { ...opts, siteKey: "" }), true);
  assert.equal(f.mock.callCount(), 0);
});

test("a missing token is refused while Cloudflare answers, and let through while it is down", async () => {
  process.env.TURNSTILE_SECRET_KEY = "s";
  answer({ success: false, "error-codes": ["missing-input-response"] });
  for (const t of [undefined, "", 5, {}]) assert.equal(await humanOk(t, opts), false);
  mock.restoreAll();
  mock.method(console, "error", () => {});
  answer({}, 503);
  assert.equal(await humanOk("", opts), true);
});

test("an oversized token is refused without asking Cloudflare", async () => {
  process.env.TURNSTILE_SECRET_KEY = "s";
  const f = answer(good);
  assert.equal(await humanOk("x".repeat(2049), opts), false);
  assert.equal(f.mock.callCount(), 0);
});

test("a good token passes, and the secret, token and IP are what is sent", async () => {
  process.env.TURNSTILE_SECRET_KEY = "s";
  const f = answer(good);
  assert.equal(await humanOk("tok", opts), true);
  assert.deepEqual(JSON.parse(f.mock.calls[0].arguments[1].body), { secret: "s", response: "tok", remoteip: "203.0.113.9" });
});

test("a token from another site or another form is refused", async () => {
  process.env.TURNSTILE_SECRET_KEY = "s";
  answer({ ...good, hostname: "evil.example" });
  assert.equal(await humanOk("tok", opts), false);
  mock.restoreAll();
  answer({ ...good, action: "newsletter" });
  assert.equal(await humanOk("tok", opts), false);
});

test("invalid and reused tokens are refused", async () => {
  process.env.TURNSTILE_SECRET_KEY = "s";
  for (const code of ["invalid-input-response", "timeout-or-duplicate", "bad-request"]) {
    answer({ success: false, "error-codes": [code] });
    assert.equal(await humanOk("tok", opts), false);
    mock.restoreAll();
  }
});

test("an outage at Cloudflare or a wrong secret does not close the forms", async () => {
  process.env.TURNSTILE_SECRET_KEY = "s";
  mock.method(console, "error", () => {});
  mock.method(globalThis, "fetch", async () => { throw new Error("timeout"); });
  assert.equal(await humanOk("tok", opts), true);
  for (const [body, status] of [[{}, 503], [{ success: false, "error-codes": ["internal-error"] }, 200], [{ success: false, "error-codes": ["invalid-input-secret"] }, 200]]) {
    mock.restoreAll();
    mock.method(console, "error", () => {});
    answer(body, status);
    assert.equal(await humanOk("tok", opts), true);
  }
});

test("the page and the server hold the same site key, and never a Cloudflare test key", () => {
  const client = read("site/newsletter.js").match(/var SITE_KEY = "([^"]*)"/)[1];
  assert.equal(client, SITE_KEY);
  assert.doesNotMatch(client, /^[123]x0000/);
});

test("the CSP lets the widget load", () => {
  const csp = read("netlify.toml").match(/Content-Security-Policy = "([^"]*)"/)[1];
  for (const d of ["script-src", "frame-src"]) {
    assert.match(csp.split(";").find((x) => x.trim().startsWith(d)), /https:\/\/challenges\.cloudflare\.com/);
  }
});

test("each form names the same action as the function it posts to", () => {
  const pairs = [
    ["site/newsletter.js", "newsletter-signup", "newsletter"], ["site/site.js", "checklist-signup", "checklist"],
    ["site/support-box.js", "support-message", "support"], ["site/send-to-mac.js", "send-to-mac", "send-to-mac"],
    ["site/students.js", "student-discount", "student"], ["site/recover/recover.js", "purchases-recover", "recover"],
    ["site/outbound-veil/trial.js", "outbound-veil-reminder", "trial-reminder"],
    ["site/vitae/plus/recover.js", "vitae-license", "vitae-recover"],
  ];
  for (const [page, fn, action] of pairs) {
    assert.match(read(page), new RegExp(`(plHuman|human)\\(form, "${action}"\\)`), page);
    assert.match(read(`netlify/functions/${fn}.mjs`), new RegExp(`humanOk\\(body\\.human, \\{ action: "${action}"`), fn);
  }
  assert.match(read("site/trial-reminder.js"), /human\(form, "trial-reminder"\)/);
  assert.match(read("netlify/lib/trial-reminder.mjs"), /humanOk\(body\.human, \{ action: "trial-reminder"/);
});

test("every page with a protected form also loads newsletter.js, which holds the check", () => {
  const forms = /src="[^"]*\/(send-to-mac|support-box|students|trial-reminder|recover\/recover|plus\/recover|outbound-veil\/trial)\.js|data-list-signup/;
  const missing = readdirSync(join(ROOT, "site"), { recursive: true })
    .filter((f) => f.endsWith(".html"))
    .filter((f) => { const t = read(join("site", f)); return forms.test(t) && !t.includes("/newsletter.js"); });
  assert.deepEqual(missing, []);
});
