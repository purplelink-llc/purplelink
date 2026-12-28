// Tests for the words on the Buddy button (words() in site/buddy-chat/loader.js). No network, no browser.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const SRC = fs.readFileSync(path.join(ROOT, "site/buddy-chat/loader.js"), "utf8");

function draw(pathname, { lang = "en", phone = false } = {}) {
  const head = [];
  const body = [];
  const scrollers = [];
  const el = (tag) => {
    const n = { tag, attrs: {}, kids: [], names: new Set() };
    n.classList = {
      add: (c) => n.names.add(c), contains: (c) => n.names.has(c),
      toggle: (c, on) => (on ? n.names.add(c) : n.names.delete(c)),
    };
    n.setAttribute = (k, v) => { n.attrs[k] = v; };
    n.appendChild = (k) => n.kids.push(k);
    n.addEventListener = () => {};
    return n;
  };
  const window = {
    scrollY: 0,
    addEventListener: (type, fn) => { if (type === "scroll") scrollers.push(fn); },
    matchMedia: () => ({ matches: phone }),
  };
  const document = {
    readyState: "complete", documentElement: { dataset: {}, lang }, createElement: el, addEventListener() {},
    querySelectorAll: () => [],
    head: { appendChild: (n) => head.push(n) },
    body: { appendChild: (n) => body.push(n), classList: { contains: () => false } },
  };
  const now = () => Date.parse("2026-12-24T12:00:00Z"); // before the holdout: the button is always drawn
  vm.runInNewContext(SRC, { window, document, location: { pathname }, Date: { now, parse: Date.parse } });
  head.find((n) => n.tag === "link").onload();
  const btn = body[0];
  const scrollTo = (y) => { window.scrollY = y; scrollers.forEach((f) => f()); };
  return { btn, text: btn.kids[0].textContent, scrollTo };
}

test("an app's own page names the app, every other page says Ask Buddy", () => {
  assert.equal(draw("/moderntex/").text, "Ask about ModernTex (AI)");
  assert.equal(draw("/suite/").text, "Ask about the Mac Suite (AI)");
  for (const p of ["/", "/guides/best-mac-latex-editors/", "/moderntex/whats-new/", "/constructor/"]) {
    assert.equal(draw(p).text, "Ask Buddy (AI)", p);
  }
});

test("a phone gets the short words, another language gets no English sentence", () => {
  assert.equal(draw("/moderntex/", { phone: true }).text, "Ask Buddy (AI)");
  assert.equal(draw("/de/moderntex/", { lang: "de" }).text, "Buddy (AI)");
});

test("the button always says it is AI, and its accessible name is the words on it", () => {
  for (const [p, o] of [["/"], ["/keyfeel/"], ["/fr/moderntex/", { lang: "fr" }]]) {
    const { btn, text } = draw(p, o);
    assert.match(text, /\(AI\)$/);
    assert.equal(btn.attrs["aria-label"], text);
  }
});

test("scrolling marks the button, so the phone layout can drop the words, and going back restores them", () => {
  const { btn, scrollTo } = draw("/");
  assert.equal(btn.names.has("bc-scrolled"), false);
  scrollTo(900);
  assert.equal(btn.names.has("bc-scrolled"), true);
  scrollTo(0);
  assert.equal(btn.names.has("bc-scrolled"), false);
});
