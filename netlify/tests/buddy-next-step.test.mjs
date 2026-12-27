// Tests for the next-step buttons under a Buddy reply (nextSteps in site/buddy-chat/chat.js).
// The replies are real ones from backend/buddy_eval.py, shortened. Nothing touches a network.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const SRC = fs.readFileSync(path.join(ROOT, "site/buddy-chat/chat.js"), "utf8");
const window = { addEventListener() {} };
vm.runInNewContext(SRC, { window, document: {}, location: { pathname: "/", hostname: "purplelink.llc", search: "" }, URL });

const steps = (reply, { q = "", links = [], here = "/", buy = false } = {}) =>
  Array.from(window.BuddyChat.nextSteps(reply, q, links, here, buy)).map((s) => `${s.label} > ${s.href || s.kind}`);

test("a reply that links a product gets one button with its name", () => {
  assert.deepEqual(steps("ModernTex is $19.99 once.", { links: ["/moderntex/"] }), ["Open ModernTex > /moderntex/"]);
  assert.deepEqual(steps("Yes, ModernPaper is a PDF reader.", { links: ["/modernpaper/"] }), ["Open ModernPaper > /modernpaper/"]);
  assert.deepEqual(steps("Paper Review is the tool for that.", { links: ["/tools/paper-review/"] }), ["Open Paper Review > /tools/paper-review/"]);
});

test("a reply that names one product without a link still gets the button", () => {
  assert.deepEqual(steps("Paper Review fits. A standard review costs $14."), ["Open Paper Review > /tools/paper-review/"]);
  assert.deepEqual(steps("Keyfeel, Panely and Summonly each work on two Macs."), [], "several products: no guess");
  assert.deepEqual(steps("Legroom could fit. How full is the disk?"), [], "Buddy asked something: wait for the answer");
});

test("on the product's own page the button goes to the trial, never to the same page", () => {
  const on = (here, buy) => steps("ModernTex is $19.99 once.", { links: ["/moderntex/"], here, buy });
  assert.deepEqual(on("/moderntex/", true), ["Get the free trial > #buy"]);
  assert.deepEqual(on("/de/moderntex/", true), ["Get the free trial > #buy"]);
  assert.deepEqual(on("/moderntex/", false), []);
  assert.deepEqual(on("/moderntex/whats-new/", true), ["Open ModernTex > /moderntex/"], "a page under the product is another page");
  assert.deepEqual(steps("The Mac Suite is $99.99 once.", { links: ["/suite/"], here: "/suite/", buy: true }), ["Go to the price > #buy"]);
  assert.deepEqual(steps("The guide covers it.", { links: ["/guides/a/"], here: "/guides/a/" }), []);
});

test("a no gets no product button", () => {
  for (const reply of [
    "No, Tapefolio needs macOS 26 or later on Apple silicon only.",
    "No. Tapefolio is a Mac app.",
    "Tapefolio does not run on Windows. You can try it free on a Mac.",
    "Tapefolio doesn\u2019t run on Intel Macs.",
    "Unfortunately Tapefolio needs a newer Mac.",
    "I don't know whether Tapefolio does that.",
  ]) assert.deepEqual(steps(reply, { links: ["/tapefolio/"] }), [], reply);
});

test("a negative word after the first sentence, or about Buddy itself, does not hide the button", () => {
  assert.deepEqual(steps("Vitae is a Mac app for academics. It does not need an account.", { links: ["/vitae/"] }), ["Open Vitae > /vitae/"]);
  assert.deepEqual(steps("I can compare them, but I don't have Texpad's price. ModernTex is $19.99.", { links: ["/moderntex/"] }),
    ["Open ModernTex > /moderntex/"]);
});

test("refunds, cancellations and faults get no product button", () => {
  for (const q of ["Can I get a refund for Keyfeel?", "How do I cancel?", "Keyfeel keeps crashing", "Keyfeel won\u2019t open", "I was charged twice"]) {
    assert.deepEqual(steps("Keyfeel has a 14-day refund.", { q, links: ["/keyfeel/"] }), [], q);
  }
  assert.deepEqual(steps("The page has the fix.", { q: "it keeps crashing", links: ["/latex-errors/overfull-hbox/"] }),
    ["Open this page > /latex-errors/overfull-hbox/"], "help pages stay");
});

test("two buttons at most, in the order Buddy linked them, without repeats", () => {
  assert.deepEqual(steps("Compare them.", { links: ["/moderntex/", "/moderntex/", "/modernpaper/", "/vitae/"] }),
    ["Open ModernTex > /moderntex/", "Open ModernPaper > /modernpaper/"]);
  assert.deepEqual(steps("Legroom fits.", { links: ["/legroom/", "/guides/show-free-disk-space-mac-menu-bar/"] }),
    ["Open Legroom > /legroom/", "Read the guide > /guides/show-free-disk-space-mac-menu-bar/"]);
});

test("when Buddy points to the free check, the button opens it instead of the $3 page", () => {
  const reply = 'Yes, there is. The free Citation Gap check starts with the "Free Citation Gap check" button in this chat.';
  assert.deepEqual(steps(reply), ["Free Citation Gap check > free_check"]);
});

test("every page a button can open exists, and every app page has the #buy row", () => {
  const maps = [...SRC.matchAll(/var (APPS|OTHERS) = \{([^}]+)\}/g)];
  assert.equal(maps.length, 2);
  for (const [, which, body] of maps) {
    for (const [, key] of body.matchAll(/"([a-z/-]+)": "/g)) {
      const html = fs.readFileSync(path.join(ROOT, "site", key, "index.html"), "utf8");
      if (which === "APPS") assert.match(html, /id="buy"/, key);
    }
  }
});

test("someone with an order, a key or a payment problem is not offered a product", () => {
  for (const q of ["I paid but nothing arrived", "I lost my license key", "I already own ModernTex", "I bought it and got no email"]) {
    assert.deepEqual(steps("ModernTex keys come by email.", { q, links: ["/moderntex/"] }), [], q);
  }
  assert.deepEqual(steps("ModernTex needs a key after the trial.", { q: "Do I need a license key?", links: ["/moderntex/"] }), ["Open ModernTex > /moderntex/"]);
  assert.deepEqual(steps("Enter your checkout email there.", { q: "I lost my license key", links: ["/recover/"] }), ["Get my key again > /recover/"]);
});

test("a card number is caught before it is sent, and other numbers are not", () => {
  const { hasCard } = window.BuddyChat;
  for (const t of ["my card is 4242 4242 4242 4242", "4242424242424242", "amex 3782-822463-10005", "4242 4242 4242 4242 12/29", "4242  4242  4242  4242"]) assert.equal(hasCard(t), true, t);
  for (const t of ["4242 4242 4242 4243", "order 20261226001", "arXiv 2412.01234", "call 404 555 0199", "l.1234 Missing $ inserted"]) assert.equal(hasCard(t), false, t);
});

test("a page under a product counts as that product", () => {
  const at = (pathname) => {
    const w = { addEventListener() {} };
    vm.runInNewContext(SRC, { window: w, document: {}, location: { pathname, hostname: "purplelink.llc", search: "" }, URL });
    return w.BuddyChat.pageKey();
  };
  assert.equal(at("/moderntex/"), "moderntex");
  assert.equal(at("/de/moderntex/index.html"), "moderntex");
  assert.equal(at("/pt-br/moderntex/"), "moderntex");
  assert.equal(at("/scholar-utility-belt/pro/"), "scholar-utility-belt");
  assert.equal(at("/tools/paper-review/"), "tools/paper-review");
  assert.equal(at("/tools/paper-review/packs/"), "tools/paper-review/packs");
  assert.equal(at("/"), "");
});

test("only Purplelink's GitHub and the App Store open off the site", () => {
  const { safeLink } = window.BuddyChat;
  assert.equal(safeLink("https://apps.apple.com/us/app/globepin/id6762313540").href, "https://apps.apple.com/us/app/globepin/id6762313540");
  for (const u of ["https://apps.apple.com.evil.example/us/app/x/id1", "http://apps.apple.com/us/app/x/id1", "https://evil.example/", "https://apps.apple.com/us/app/x/id1?u=1"]) assert.equal(safeLink(u), null, u);
});
