// The "newest release" pick shared by the app download functions: beta-channel versions stay out.
//
// Run with: node --test netlify/tests/release-pick.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { dmgVersion, compareVersions, channelVersions, pickLatestDmg, isPrerelease } from "../lib/release-pick.mjs";

const item = (file, channel) =>
  `<item><title>x</title><enclosure url="https://purplelink.llc/.netlify/functions/app-download?update=${file}" sparkle:edSignature="s" length="1"/>${channel ? `<sparkle:channel>${channel}</sparkle:channel>` : ""}</item>`;
const feed = (...items) => `<?xml version="1.0"?><rss><channel>${items.join("\n")}</channel></rss>`;

test("versions are read from the file name, paid or trial, two or three parts", () => {
  assert.deepEqual(dmgVersion("Keyfeel-1.10.0.dmg"), [1, 10, 0]);
  assert.deepEqual(dmgVersion("ModernTex-Trial-3.2.0.dmg"), [3, 2, 0]);
  assert.deepEqual(dmgVersion("Vitae-0.2.dmg"), [0, 2]);
  assert.equal(dmgVersion("appcast.xml"), null);
  assert.equal(compareVersions([1, 0], [1, 0, 0]), 0);
  assert.ok(compareVersions([1, 10, 0], [1, 9, 9]) > 0);
});

test("with no beta in the feed the newest DMG wins, as before", () => {
  const xml = feed(item("App-1.1.0.dmg"), item("App-1.0.0.dmg"));
  assert.equal(pickLatestDmg(["App-1.0.0.dmg", "App-1.10.0.dmg", "App-1.1.0.dmg"], xml), "App-1.10.0.dmg");
});

test("a beta-channel version is skipped, paid and trial alike", () => {
  const xml = feed(item("App-1.2.0.dmg", "beta"), item("App-1.1.0.dmg"));
  assert.equal(pickLatestDmg(["App-1.1.0.dmg", "App-1.2.0.dmg"], xml), "App-1.1.0.dmg");
  assert.equal(pickLatestDmg(["App-Trial-1.1.0.dmg", "App-Trial-1.2.0.dmg"], xml), "App-Trial-1.1.0.dmg");
  assert.deepEqual(channelVersions(xml), { betas: [[1, 2, 0]], items: 2 });
});

test("a regular release newer than the beta is picked again", () => {
  const xml = feed(item("App-1.3.0.dmg"), item("App-1.2.0.dmg", "beta"), item("App-1.1.0.dmg"));
  assert.equal(pickLatestDmg(["App-1.1.0.dmg", "App-1.2.0.dmg", "App-1.3.0.dmg"], xml), "App-1.3.0.dmg");
});

test("when only a beta exists there is no release to hand out", () => {
  assert.equal(pickLatestDmg(["App-0.9.0.dmg"], feed(item("App-0.9.0.dmg", "beta"))), null);
});

test("a missing, empty or garbled feed excludes nothing", () => {
  const names = ["App-1.0.0.dmg", "App-1.2.0.dmg"];
  for (const xml of [null, "", "<rss>not xml", feed()]) assert.equal(pickLatestDmg(names, xml), "App-1.2.0.dmg");
});

test("URL-encoded and path-style enclosures are both understood", () => {
  const xml = feed(
    `<item><enclosure url="https://example.invalid/dl/App-2.0.0.dmg"/><sparkle:channel>beta</sparkle:channel></item>`,
    `<item><enclosure url="https://example.invalid/x?update=App%2D1.9.0.dmg"/></item>`,
  );
  assert.equal(pickLatestDmg(["App-1.9.0.dmg", "App-2.0.0.dmg"], xml), "App-1.9.0.dmg");
});

test("a -beta.N name sorts below its release and numerically among betas", () => {
  assert.deepEqual(dmgVersion("ModernTex-3.5.0-beta.1.dmg"), [3, 5, 0, -1, 1]);
  assert.ok(isPrerelease(dmgVersion("ModernTex-3.5.0-beta.1.dmg")));
  assert.ok(!isPrerelease(dmgVersion("ModernTex-3.5.0.dmg")));
  assert.ok(compareVersions(dmgVersion("App-3.5.0-beta.1.dmg"), dmgVersion("App-3.5.0.dmg")) < 0);
  assert.ok(compareVersions(dmgVersion("App-3.5.0-beta.1.dmg"), dmgVersion("App-3.4.7.dmg")) > 0);
  assert.ok(compareVersions(dmgVersion("App-3.5.0-beta.2.dmg"), dmgVersion("App-3.5.0-beta.10.dmg")) < 0);
});

test("a -beta.N DMG is never the newest pick, even with no feed", () => {
  const names = ["App-3.4.7.dmg", "App-3.5.0-beta.1.dmg"];
  assert.equal(pickLatestDmg(names, null), "App-3.4.7.dmg");
  assert.equal(pickLatestDmg(names, feed(item("App-3.5.0-beta.1.dmg", "beta"), item("App-3.4.7.dmg"))), "App-3.4.7.dmg");
  assert.equal(pickLatestDmg([...names, "App-3.5.0.dmg"], null), "App-3.5.0.dmg");
  assert.equal(channelVersions(feed(item("App-3.5.0-beta.1.dmg", "beta"))).items, 1);
});

// latestReleasedDmg reads the store itself: a failed appcast read must not drop the beta filter.
test("latestReleasedDmg: an appcast read that keeps failing throws instead of serving the beta", async () => {
  const { latestReleasedDmg } = await import("../lib/release-pick.mjs");
  const names = ["App-1.1.0.dmg", "App-1.2.0.dmg"]; // 1.2.0 is a beta in the real feed
  const store = {
    list: async () => ({ blobs: names.map((key) => ({ key })) }),
    get: async () => { throw new Error("blobs 503"); },
  };
  const orig = console.error; console.error = () => {};
  try {
    await assert.rejects(latestReleasedDmg(store, /^App-.*\.dmg$/), /appcast_unreadable/);
  } finally { console.error = orig; }
});

test("latestReleasedDmg: one failed read is retried and the beta stays out", async () => {
  const { latestReleasedDmg } = await import("../lib/release-pick.mjs");
  const names = ["App-1.1.0.dmg", "App-1.2.0.dmg"];
  let n = 0;
  const store = {
    list: async () => ({ blobs: names.map((key) => ({ key })) }),
    get: async () => { if (n++ === 0) throw new Error("blip"); return feed(item("App-1.2.0.dmg", "beta"), item("App-1.1.0.dmg")); },
  };
  assert.equal(await latestReleasedDmg(store, /^App-.*\.dmg$/), "App-1.1.0.dmg");
});

test("latestReleasedDmg: a missing appcast (null) still excludes nothing, as before", async () => {
  const { latestReleasedDmg } = await import("../lib/release-pick.mjs");
  const store = { list: async () => ({ blobs: [{ key: "App-1.2.0.dmg" }] }), get: async () => null };
  assert.equal(await latestReleasedDmg(store, /^App-.*\.dmg$/), "App-1.2.0.dmg");
});
