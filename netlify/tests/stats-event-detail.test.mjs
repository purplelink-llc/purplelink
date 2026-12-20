// stats.mjs eventDetail: chat, promo and site click details are listed in full, beyond the top 60 otherEventDetail
// keeps, and other event types stay out of it. The blob store is stubbed.
//
// Run with: node --experimental-test-module-mocks --test netlify/tests/stats-event-detail.test.mjs

import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

const store = new Map();
const blobsModule = {
  getStore: () => ({
    list: async ({ prefix }) => ({ blobs: [...store.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })) }),
    get: async (k) => store.get(k) ?? null,
  }),
};
try { mock.module("@netlify/blobs", { exports: blobsModule }); } catch { mock.module("@netlify/blobs", { namedExports: blobsModule }); }

const env = { STATS_TOKEN: "tok" };
globalThis.Netlify = { env: { get: (k) => env[k] } };
const { default: handler, EVENT_DETAIL_RE } = await import("../functions/stats.mjs");

const TODAY = new Date().toISOString().slice(0, 10);
let n = 0;
const put = (rec) => store.set(`ev/${TODAY}/${String(++n).padStart(6, "0")}`, { ts: Date.now(), host: "purplelink.llc", vid: "v", ...rec });
const call = async () => (await handler(new Request("https://purplelink.llc/.netlify/functions/stats?token=tok&days=2"))).json();

beforeEach(() => { store.clear(); n = 0; });

test("a small click detail is kept in eventDetail even when 70 bigger details push it out of otherEventDetail", async () => {
  for (let i = 0; i < 70; i++) for (let j = 0; j < 3; j++) put({ type: "outbound_click", path: "/", meta: `site${i}.example` });
  put({ type: "home_cta", path: "/", meta: "hero-see-apps" });
  put({ type: "game_end", path: "/games/", meta: "linkle:win" });
  put({ type: "bio_link", path: "/ball-lab/", meta: "ball_lab" });
  const body = await call();
  assert.equal(body.otherEventDetail.some((e) => e.key === "home_cta: hero-see-apps"), false, "cut from the top-60 list");
  const keys = body.eventDetail.map((e) => e.key);
  assert.ok(keys.includes("home_cta: hero-see-apps"));
  assert.ok(keys.includes("game_end: linkle:win"));
  assert.ok(keys.includes("bio_link: ball_lab"));
  assert.equal(keys.some((k) => k.startsWith("outbound_click")), false, "other types stay out");
});

test("the filter matches the click events by full name, not by a shared prefix", () => {
  for (const k of ["chat_open: /", "promo_seen: moderntex", "home_cta: x", "sticky_cta: moderntex", "ball_lab_play: tap",
    "ball_lab_share: copy", "game_start: chess-puzzles", "game_end: linkle:win", "bio_link: brief", "trial_email_offer: other",
    "mac_only_note: Vitae"]) assert.ok(EVENT_DETAIL_RE.test(k), k);
  for (const k of ["home_ctaX: x", "game_started: x", "checkout_click: x", "steam_click: x"]) assert.equal(EVENT_DETAIL_RE.test(k), false, k);
});
