// The behaviour block at the end of site/analytics.js, run in a small fake page: what it names and sends, what it never
// touches (form fields, keys, text), the cursor sample's opt-outs (Global Privacy Control, European time zones), and
// that the batch it sends stays under the server's size cap in the worst case.
//
// Run with: node --test netlify/tests/behaviour-client.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { sanitizeBatch, MAX_BX_BYTES } from "../lib/behaviour.mjs";

const src = readFileSync(new URL("../../site/analytics.js", import.meta.url), "utf8");

// A fake element. `sel` lists the simple selectors it matches; closest() walks up the parents.
function node(tag, { id = "", attrs = {}, sel = [], parent = null, text = "" } = {}) {
  const e = {
    nodeType: 1, tagName: tag.toUpperCase(), id, parentElement: parent, previousElementSibling: null, textContent: text,
    attrs: { ...attrs }, sel: [tag, ...(id ? ["#" + id] : []), ...sel],
    getAttribute: (k) => (k in e.attrs ? e.attrs[k] : null),
    setAttribute: (k, v) => { e.attrs[k] = String(v); },
    hasAttribute: (k) => k in e.attrs,
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 300, height: 90 }),
    matches: (s) => s.split(/\s*,\s*/).some((one) => e.sel.includes(one.trim())),
    closest: (s) => { for (let c = e; c; c = c.parentElement) if (c.matches(s)) return c; return null; },
  };
  return e;
}

function page({ gpc = false, tz = "America/New_York", random = 0, dnt = "", ids = ["pricing", "checkout-btn"], els = [], io = false } = {}) {
  const beacons = [];
  const docL = [], winL = [], timers = new Map();
  let t = 1000, timerId = 0;
  const body = node("body");
  const main = node("main", { parent: body });
  const sb = {
    navigator: { sendBeacon: (_u, blob) => { beacons.push(JSON.parse(blob.parts[0])); return true; }, doNotTrack: dnt, globalPrivacyControl: gpc },
    Blob: class { constructor(parts) { this.parts = parts; } },
    URL, URLSearchParams, Date, JSON, String, RegExp, Object, Array,
    Math: Object.assign(Object.create(Math), { random: () => random }),
    Intl: { DateTimeFormat: () => ({ resolvedOptions: () => ({ timeZone: tz }) }) },
    performance: { now: () => t },
    setTimeout: (f, ms) => { timers.set(++timerId, { at: t + ms, f }); return timerId; }, clearTimeout: (id) => { timers.delete(id); },
    document: {
      referrer: "", body, documentElement: { scrollHeight: 4000 }, visibilityState: "visible",
      querySelector: (s) => els.find((e) => e.matches(s)) || null, querySelectorAll: (s) => (s === "[id]" ? ids.map((id) => ({ id })) : els.filter((e) => e.matches(s))),
      addEventListener: (type, f) => docL.push([type, f]),
    },
    location: { search: "", pathname: "/moderntex/", host: "purplelink.llc", hostname: "purplelink.llc", href: "https://purplelink.llc/moderntex/", origin: "https://purplelink.llc" },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    innerWidth: 1000, innerHeight: 800, scrollY: 0,
    getComputedStyle: () => ({ cursor: "auto" }),
    addEventListener: (type, f) => winL.push([type, f]),
  };
  sb.window = sb;
  const observers = [];
  if (io) sb.IntersectionObserver = class { constructor(cb) { this.cb = cb; this.els = []; observers.push(this); } observe(e) { this.els.push(e); } disconnect() {} };
  vm.runInNewContext(src, sb);
  const fire = (list, type, ev = {}) => { for (const [ty, f] of list) if (ty === type) f(ev); };
  return {
    sb, beacons, docL, winL, main, body, node, observers,
    tick: (ms) => { t += ms; for (const [id, x] of [...timers]) if (x.at <= t) { timers.delete(id); x.f(); } },
    doc: (type, ev) => fire(docL, type, ev),
    win: (type, ev) => fire(winL, type, ev),
    click: (target, x = 50, y = 40) => fire(docL, "click", { target, clientX: x, clientY: y }),
    bx: () => beacons.filter((b) => b.t === "bx"),
  };
}

test("nothing is sent before the visitor presses, types or scrolls, and one batch is sent when the page is hidden", () => {
  const p = page();
  p.win("pagehide");
  assert.equal(p.bx().length, 0);
  p.win("pointerdown");
  p.click(p.main);
  p.win("pagehide");
  assert.equal(p.bx().length, 1);
  const b = p.bx()[0];
  assert.equal(b.p, "/moderntex/");
  assert.equal(b.v.n, 1);
  assert.equal(b.v.c[0][0], "main");
  p.win("pagehide");
  assert.equal(p.bx().length, 1, "an empty second flush sends nothing");
});

test("no key, input or text-selection listener is added; the only keydown listener is the existing interaction flag", () => {
  const p = page();
  const watch = ["keydown", "keyup", "keypress", "input", "change", "beforeinput", "selectionchange", "select", "copy", "paste"];
  assert.deepEqual(p.docL.filter(([t]) => watch.includes(t)).map(([t]) => t), []);
  assert.deepEqual(p.winL.filter(([t]) => watch.includes(t)).map(([t]) => t), ["keydown"]);
});

test("clicks inside a form field are ignored; names never carry text, links or values", () => {
  const p = page();
  p.win("pointerdown");
  const form = p.node("form", { parent: p.main });
  const input = p.node("input", { parent: form, attrs: { value: "jane@example.com" } });
  const editor = p.node("div", { parent: p.main, attrs: { contenteditable: "" }, sel: ["[contenteditable]"] });
  const inEditor = p.node("span", { parent: editor, sel: ["[contenteditable] *"] });
  const link = p.node("a", { parent: p.main, attrs: { href: "https://secret.example/?token=abc" }, sel: ["a[href]"], text: "Read my secret" });
  const btn = p.node("button", { parent: p.main, attrs: { "data-track": "Home_CTA:ModernTex!" }, sel: ["button", "[data-track]"] });
  const priced = p.node("div", { id: "pricing", parent: p.main });
  const deep = p.node("span", { parent: priced, text: "$19.99 once" });
  for (const t of [input, editor, inEditor, link, btn, deep]) p.click(t);
  p.win("pagehide");
  const names = p.bx()[0].v.c.map((c) => c[0]);
  assert.deepEqual(names, ["main>a", "dt:home_cta:moderntex", "#pricing>span"]);
  const raw = JSON.stringify(p.bx()[0]);
  for (const bad of ["jane", "secret", "token", "Read my", "19.99"]) assert.ok(!raw.includes(bad), bad);
  assert.ok(sanitizeBatch(p.bx()[0].v), "every name passes the server's check");
});

test("rage clicks (3 within 600 ms near one spot) and dead clicks on a picture are counted once each", () => {
  const p = page();
  p.win("pointerdown");
  const img = p.node("img", { parent: p.main });
  for (let i = 0; i < 4; i++) { p.click(img, 100, 100); p.tick(150); }
  p.win("pagehide");
  const v = p.bx()[0].v;
  assert.deepEqual(v.r, ["main>img"]);
  assert.equal(v.d.length, 4);
});

test("time to first buy click and hesitation (mouse rests 500 ms on the buy button, no click)", () => {
  const p = page();
  p.win("pointerdown");
  const buy = p.node("button", { id: "checkout-btn", parent: p.main, sel: ["button"] });
  const trial = p.node("a", { parent: p.main, attrs: { href: "/.netlify/functions/moderntex-download?trial=1" }, sel: ["a[href]", 'a[href*="-download?trial=1"]'] });
  p.doc("pointerover", { pointerType: "mouse", target: buy, relatedTarget: p.main });
  p.tick(800);
  p.doc("pointerout", { pointerType: "mouse", target: buy, relatedTarget: p.main });
  p.tick(5000);
  p.click(trial);
  p.doc("pointerover", { pointerType: "touch", target: buy });
  p.win("pagehide");
  const v = p.bx()[0].v;
  assert.deepEqual(v.hv, { buy: [1, 0] });
  assert.equal(v.f.trial, 5800);
  assert.equal(v.f.buy, undefined);
});

test("cursor grid: only on sampled views, never with Global Privacy Control or a European time zone", () => {
  const move = (p) => { p.win("pointerdown"); for (let i = 0; i < 30; i++) { p.doc("pointermove", { pointerType: "mouse", clientX: 30 * i, clientY: 20 * i }); p.tick(120); } p.win("pagehide"); return p.bx()[0].v.m; };
  assert.match(move(page({ random: 0.01 })), /^[0-9a-z]+:[0-9a-z]+(,[0-9a-z]+:[0-9a-z]+)*$/);
  assert.equal(move(page({ random: 0.5 })), undefined);
  assert.equal(move(page({ random: 0.01, gpc: true })), undefined);
  assert.equal(move(page({ random: 0.01, tz: "Europe/London" })), undefined);
  assert.equal(move(page({ random: 0.01, tz: "Europe/Berlin" })), undefined);
});

test("Do Not Track: no behaviour listener at all", () => {
  const p = page({ dnt: "1" });
  assert.equal(p.docL.length, 0);
});

test("worst case stays under the server's cap: 100 long-named clicks, 20 rage bursts and a full cursor grid", () => {
  const p = page({ random: 0.01 });
  p.win("pointerdown");
  let parent = p.main;
  for (let i = 0; i < 6; i++) { const d = p.node("section", { parent }); d.previousElementSibling = p.node("section"); parent = d; }
  const leaf = p.node("img", { parent });
  for (let i = 0; i < 100; i++) { p.click(leaf, 10 * (i % 90), 7 * i); p.tick(100); }
  for (let y = 0; y < 25; y++) for (let x = 0; x < 10; x++) { p.doc("pointermove", { pointerType: "mouse", clientX: 100 * x + 5, clientY: 32 * y + 5 }); p.tick(110); }
  p.win("pagehide");
  const b = p.bx()[0];
  const size = JSON.stringify(b).length;
  assert.ok(size <= 3800 && size < MAX_BX_BYTES, `batch is ${size} bytes`);
  assert.ok(b.v.c.length > 0);
});

test("an id added after the page loaded (for example from pasted text) is never used in a name", () => {
  const p = page();
  p.win("pointerdown");
  const out = p.node("div", { id: "my-private-heading", parent: p.main });
  p.click(p.node("p", { parent: out }));
  p.win("pagehide");
  assert.deepEqual(p.bx()[0].v.c.map((c) => c[0]), ["main>div>p"]);
});

test("a mouse that only rests on the buy button, with no press or scroll, still sends the hesitation", () => {
  const p = page();
  const buy = p.node("button", { id: "checkout-btn", parent: p.main, sel: ["button"] });
  p.doc("pointerover", { pointerType: "mouse", target: buy, relatedTarget: p.main });
  p.tick(900);
  p.win("pagehide");
  assert.equal(p.bx().length, 1);
  assert.deepEqual(p.bx()[0].v.hv, { buy: [1, 0] });
});

test("touch alone does not unlock a batch", () => {
  const p = page();
  p.doc("pointermove", { pointerType: "touch", clientX: 5, clientY: 5 });
  p.win("pagehide");
  assert.equal(p.bx().length, 0);
});

test("dwell: a price block taller than the screen counts while it fills half the screen; ModernTex falls back to the buy box", () => {
  const body = node("body");
  const hero = node("div", { id: "buy", parent: body });
  const buy = node("button", { id: "checkout-btn", parent: hero, sel: ["button"] });
  const p = page({ els: [buy], io: true });
  p.win("pointerdown");
  const [obs] = p.observers;
  const pricing = obs.els.find((e) => e.getAttribute("data-bx-k") === "pricing");
  assert.equal(pricing, hero, "the buy button's parent stands in for the price block");
  const at = (e, on, ratio, h) => obs.cb([{ target: e, isIntersecting: on, intersectionRatio: ratio, intersectionRect: { height: h }, rootBounds: { height: 800 } }]);
  at(pricing, true, 0.3, 700);   // tall block filling most of the screen
  at(buy, true, 0.2, 10);        // barely on screen: not counted
  p.tick(4000);
  at(pricing, false, 0, 0);
  p.win("pagehide");
  const w = p.bx()[0].v.w;
  assert.equal(w.pricing, 4000);
  assert.equal(w.buy, undefined);
});

// ---- buttons one by one, section order and input type ----

const TRIAL_SEL = 'a[href*="-download?trial=1"]';
// A page with a price block, two buy buttons that share one data-track, a trial link and an FAQ.
function shop(opts = {}) {
  const body = node("body");
  const price = node("section", { id: "pricing", parent: body });
  const buy1 = node("a", { parent: price, attrs: { "data-track": "buy" }, sel: ["#checkout-btn", "[data-track]", "a[href]"] });
  const buy2 = node("a", { parent: body, attrs: { "data-track": "buy" }, sel: ["#checkout-btn", "[data-track]", "a[href]"] });
  const trial = node("a", { parent: body, attrs: { "data-track": "trial_top" }, sel: [TRIAL_SEL, "[data-track]", "a[href]"] });
  const faq = node("section", { id: "faq", parent: body });
  const p = page({ els: [price, buy1, buy2, trial, faq], io: true, ...opts });
  const see = (e, on) => p.observers[1].cb([{ target: e, isIntersecting: on, intersectionRatio: on ? 1 : 0, intersectionRect: { height: on ? 90 : 0 }, rootBounds: { height: 800 } }]);
  const show = (hidden) => { p.sb.document.visibilityState = hidden ? "hidden" : "visible"; p.doc("visibilitychange"); };
  return { p, see, show, price, buy1, buy2, trial, faq };
}

test("each buy button is counted by itself: seen, time on screen, rested on, clicked; two with one data-track get two names", () => {
  const { p, see, show, buy1, buy2, trial } = shop();
  p.win("pointerdown");
  see(buy1, true);
  p.tick(3000);
  see(buy1, false);
  see(buy2, true);
  p.doc("pointerover", { pointerType: "mouse", target: buy2, relatedTarget: p.main });
  p.tick(700);
  p.click(buy2);
  show(true);
  const v = p.bx()[0].v;
  assert.deepEqual(v.pl.map((r) => r.slice()).sort((a, b) => (a[1] < b[1] ? -1 : 1)), [["b", "dt:buy", 1, 3000, 0, 0, 0], ["b", "dt:buy:2", 1, 700, 1, 1, 1]]);
  assert.equal(v.pl.some((r) => r[0] === "t"), false, "a trial link never on screen has no row");
  const clean = sanitizeBatch(v);
  assert.equal(clean.pl.length, 2, "the server accepts both names");
  // Time away does not count, and nothing already sent is sent again.
  p.tick(60000);
  show(false);
  p.tick(500);
  see(trial, true);
  p.win("pagehide");
  const w = p.bx()[1].v;
  assert.deepEqual(w.pl.find((r) => r[1] === "dt:buy:2"), ["b", "dt:buy:2", 0, 500, 0, 0, 0]);
  assert.deepEqual(w.pl.find((r) => r[0] === "t"), ["t", "dt:trial_top", 1, 0, 0, 0, 0]);
  assert.equal(w.dv, undefined, "the input type is sent once per page view");
});

test("a quick click counts as seen, and a button that leaves the screen while the page is hidden is not counted twice", () => {
  const { p, see, show, buy1, trial } = shop();
  p.win("pointerdown");
  p.click(trial);
  see(buy1, true);
  p.tick(1000);
  show(true);
  p.tick(9000);
  see(buy1, false);
  show(false);
  p.win("pagehide");
  assert.deepEqual(p.bx()[0].v.pl.find((r) => r[0] === "t"), ["t", "dt:trial_top", 1, 0, 0, 1, 0]);
  assert.equal(p.bx().flatMap((b) => b.v.pl || []).filter((r) => r[1] === "dt:buy").reduce((n, r) => n + r[3], 0), 1000);
});

test("order of moves: a section counts after a second on screen, a return is kept, each order goes once per view", () => {
  const { p, see, price, faq, buy1 } = shop();
  p.win("pointerdown");
  see(faq, true); p.tick(400); see(faq, false);      // scrolled past
  see(price, true); p.tick(1000); see(price, false);
  see(faq, true); p.tick(1000); see(faq, false);
  see(price, true); p.tick(1000); see(price, false);
  see(faq, true); p.tick(1000); see(faq, false);
  const refund = p.node("summary", { parent: p.main, text: "Trial, license, refunds and requirements" });
  p.click(refund);
  p.click(buy1);
  p.win("pagehide");
  const v = p.bx()[0].v;
  assert.deepEqual([...v.sq], ["pricing>faq", "faq>pricing", "pricing>faq>pricing", "faq>pricing>faq", "faq>refund", "refund>buy"]);
  assert.equal(sanitizeBatch(v).sq.length, v.sq.length);
  assert.ok(!JSON.stringify(p.bx()).includes("license"), "the heading's text is never sent");
});

test("input type: first real input wins; a keyboard press on a link counts as keyboard; the width is only a class", () => {
  const dv = (act, width) => { const { p, buy1 } = shop(); if (width) p.sb.innerWidth = width; p.win("pointerdown"); act(p, buy1); p.win("pagehide"); return p.bx()[0].v.dv; };
  assert.equal(dv((p) => p.doc("pointermove", { pointerType: "mouse", clientX: 1, clientY: 1 }), 1400), "mouse-l");
  assert.equal(dv((p, b) => { p.doc("pointerdown", { pointerType: "touch" }); p.click(b); }, 390), "touch-s");
  assert.equal(dv((p, b) => p.doc("click", { target: b, clientX: 0, clientY: 0, detail: 0 }), 900), "key-m");
});

test("none of it under Global Privacy Control or in a European time zone; the older counts are unchanged there", () => {
  for (const opts of [{ gpc: true }, { tz: "Europe/Berlin" }, { tz: "Atlantic/Canary" }]) {
    const { p, buy1 } = shop(opts);
    assert.equal(p.observers.length, 1);
    p.win("pointerdown");
    p.click(buy1);
    p.win("pagehide");
    const v = p.bx()[0].v;
    assert.deepEqual([v.pl, v.sq, v.dv], [undefined, undefined, undefined]);
    assert.equal(v.c.length, 1);
  }
});

test("more than 8 buttons used in one view: the clicked one goes first and the rest wait for the next batch", () => {
  const els = Array.from({ length: 12 }, (_, i) => node("a", { attrs: { "data-track": `buy_${"x".repeat(40)}${i}` }, sel: ["#checkout-btn", "[data-track]"] }));
  const p = page({ els, io: true, random: 0.01 });
  p.win("pointerdown");
  p.observers[1].cb(els.map((e) => ({ target: e, isIntersecting: true, intersectionRatio: 1, intersectionRect: { height: 90 }, rootBounds: { height: 800 } })));
  p.click(els[11]);
  for (let i = 0; i < 99; i++) p.click(els[11], i, i);
  for (let y = 0; y < 25; y++) for (let x = 0; x < 10; x++) { p.doc("pointermove", { pointerType: "mouse", clientX: 100 * x + 5, clientY: 32 * y + 5 }); p.tick(110); }
  p.win("pagehide");
  p.win("pagehide");
  const [a, b] = p.bx();
  assert.equal(a.v.pl.length, 8);
  assert.equal(a.v.pl[0][5], 1);
  assert.equal(b.v.pl.length, 4);
  assert.ok(JSON.stringify(a).length <= 3800);
  assert.equal(new Set([...a.v.pl, ...b.v.pl].map((r) => r[1])).size, 12);
});
