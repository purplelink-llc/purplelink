// The house promo card in site/site.js, run in a small fake page: which app it shows, where it goes, and that its
// events still fire the way netlify/functions/stats.mjs expects.
//
// Run with: node --test netlify/tests/house-promo.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const site = readFileSync(new URL("../../site/site.js", import.meta.url), "utf8");
const from = site.indexOf("// House promo:");
const block = site.slice(from, site.indexOf("\n})();", from) + 6);

// Runs the card on a page. `links` are the hrefs in <main>, `nav` the ones inside a nav, `has` the selectors <main>
// matches, `heads` the number of h2 sections in the guide body. Math.random is fixed to 0.99, so the random pick is
// always the last app in the list, GlobePin.
function run(path, { links = [], nav = [], has = [], heads = 3 } = {}) {
  const placed = [], events = [], timers = [];
  const el = (tag) => ({
    tagName: tag.toUpperCase(), kids: [], className: "", attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; }, appendChild(c) { this.kids.push(c); }, addEventListener() {},
  });
  const children = [];
  for (let i = 0; i < heads; i++) {
    const para = { tagName: "P", name: "p" + i, insertAdjacentElement: (where, box) => placed.push([where, para.name, box]) };
    children.push({ tagName: "H2", previousElementSibling: children.at(-1) || null }, para);
  }
  const a = (href, inNav) => ({ getAttribute: () => href, closest: (s) => (s === "nav" && inNav ? {} : null) });
  const main = {
    querySelector: (s) => (s === ".post-body" ? { children } : s.split(", ").some((one) => has.includes(one)) ? {} : null),
    querySelectorAll: () => [...links.map((h) => a(h, false)), ...nav.map((h) => a(h, true))],
  };
  const footer = { parentNode: { insertBefore: (box) => placed.push(["footer", null, box]) } };
  const window = { setTimeout: (fn, ms) => timers.push([fn, ms]), plTrack: (type, meta) => events.push([type, meta]) };
  vm.runInNewContext(block, {
    window, location: { pathname: path }, sessionStorage: { getItem: () => null, setItem() {} },
    Math: { random: () => 0.99, floor: Math.floor },
    document: {
      readyState: "interactive", createElement: el, createTextNode: (t) => ({ text: t }),
      querySelector: (s) => (s === "footer.footer" ? footer : s === "main" ? main : null),
    },
  });
  assert.ok(placed.length <= 1, "never more than one card");
  timers.forEach(([fn]) => fn());
  return { where: placed[0]?.[0], after: placed[0]?.[1], box: placed[0]?.[2], events, waits: timers.map(([, ms]) => ms), id: events[0]?.[1] };
}

test("a guide shows the app it links to most, after its first section", () => {
  const r = run("/guides/mac-system-data-huge/", { links: ["/moderntex/", "/legroom/", "/legroom/?utm_source=x", "https://example.com/"] });
  assert.equal(r.id, "legroom");
  assert.deepEqual([r.where, r.after], ["afterend", "p0"], "between the first section and the second heading");
  assert.equal(r.box.className, "house-promo house-promo--inline");
});

test("trial buttons count, links in a nav do not, and a tie goes to the first link", () => {
  const door = "/.netlify/functions/moderntex-download?src=guide&trial=1";
  assert.equal(run("/guides/overleaf-offline/", { links: [door], nav: ["/legroom/", "/legroom/"] }).id, "moderntex");
  assert.equal(run("/guides/x/", { links: ["/penpause/", "/moderntex/"] }).id, "outbound-veil");
});

test("Vitae, Panely and Summonly are matched like every other app", () => {
  for (const id of ["vitae", "panely", "summonly"]) {
    const r = run("/guides/x/", { links: [`/${id}/`, `/${id}/`, "/legroom/"] });
    assert.deepEqual([r.id, r.where, r.after], [id, "afterend", "p0"]);
  }
});

test("a tool page gets its matching app but the card stays above the footer", () => {
  const r = run("/tools/heic-to-jpg/", { links: ["/nee/", "/suite/"] });
  assert.deepEqual([r.id, r.where, r.box.className], ["nee", "footer", "house-promo"]);
});

test("a guide with a single section keeps its matching card above the footer", () => {
  const r = run("/guides/x/", { links: ["/legroom/"], heads: 1 });
  assert.deepEqual([r.id, r.where], ["legroom", "footer"]);
});

test("everything else keeps the random card above the footer", () => {
  const same = (path, opts, why) => {
    const r = run(path, opts);
    assert.deepEqual([r.id, r.where, r.box.className], ["globepin", "footer", "house-promo"], why);
  };
  same("/", { links: ["/legroom/"] }, "home page");
  same("/guides/", { links: ["/legroom/"] }, "guides index");
  same("/guides/x/", {}, "no app link");
  same("/guides/x/", { links: ["/legroom/"], has: [".guide-app-card"] }, "already has an app card");
  same("/guides/x/", { links: ["/moderntex/"], has: [".guide-mtx-card"] }, "already has the ModernTex card");
  same("/tools/x/", { links: ["/legroom/"], has: ["#checkout-btn"] }, "a page that sells something itself");
  same("/guides/x/", { links: ["/modernpaper/", "/modernpaper/", "/legroom/"] }, "best match has no card");
});

test("promo_view still fires once, 1.2 seconds after load, with the app id", () => {
  for (const r of [run("/"), run("/guides/x/", { links: ["/legroom/"] })]) {
    assert.deepEqual(r.waits, [1200]);
    assert.deepEqual(r.events, [["promo_view", r.id]]);
  }
});

test("success and upload pages still have no card", () => {
  assert.equal(run("/legroom/success/").where, undefined);
  assert.equal(run("/tools/paper-review/upload/").where, undefined);
});
