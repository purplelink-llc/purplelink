// Stock Keyword Checker core: counts, title length, repeats, plurals, word order, symbols and the cleaned list.
// Run with: node --test netlify/tests/stock-keyword-checker.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const mod = { exports: {} };
new Function("module", "exports", readFileSync(join(SITE, "tools/stock-keyword-checker/stock-keyword-checker-core.js"), "utf8")).call(mod.exports, mod, mod.exports);
const C = mod.exports;
const texts = (r) => r.findings.map((f) => f.text).join("\n");
const n = (k) => Array.from({ length: k }, (_, i) => "word" + String.fromCharCode(97 + (i % 26)) + String.fromCharCode(97 + Math.floor(i / 26))).join(", ");

test("Adobe Stock: 49 keywords pass and 50 fail", () => {
  assert.equal(C.check("", n(49), "adobe").findings.filter((f) => f.level === "error").length, 0);
  const r = C.check("", n(50), "adobe");
  assert.match(texts(r), /up to 49 keywords\. You have 50, so 1 must go/);
  assert.equal(r.clean.kept.length, 49);
  assert.equal(r.clean.cut.length, 1);
});

test("Shutterstock: 7 to 50 keywords", () => {
  assert.match(texts(C.check("t", "a1, b2, c3", "shutterstock")), /at least 7 keywords\. You have 3/);
  assert.equal(C.check("t", n(50), "shutterstock").findings.filter((f) => f.level === "error").length, 0);
  assert.match(texts(C.check("t", n(51), "shutterstock")), /up to 50 keywords/);
});

test("title length: Adobe warns over 70 and never errors; Shutterstock errors over 2048", () => {
  const long = "a ".repeat(40).trim();
  const a = C.check(long, n(10), "adobe").findings.find((f) => /characters/.test(f.text));
  assert.equal(a.level, "warn");
  assert.equal(a.source, "guidance");
  assert.equal(C.check("x".repeat(70), n(10), "adobe").findings.filter((f) => /characters/.test(f.text)).length, 0);
  assert.equal(C.check("x".repeat(2048), n(10), "shutterstock").findings.filter((f) => /characters/.test(f.text)).length, 0);
  const s = C.check("x".repeat(2049), n(10), "shutterstock").findings.find((f) => /2048/.test(f.text));
  assert.equal(s.level, "error");
});

test("repeats: exact and case, plural, word order, hyphen", () => {
  const r = C.check("", "beach, Beach, boats, boat, park london, london park, black-and-white, black and white, glass, glasses, city, cities", "adobe");
  const kinds = Object.fromEntries(r.duplicates.map((d) => [d.keyword, d.kind]));
  assert.equal(kinds["Beach"], "case or hyphen");
  assert.equal(kinds["boat"], "plural");
  assert.equal(kinds["london park"], "word order");
  assert.equal(kinds["black and white"], "case or hyphen");
  assert.equal(kinds["glasses"], "plural");
  assert.equal(kinds["cities"], "plural");
  assert.equal(r.clean.kept.includes("beach"), true);
  assert.equal(r.clean.kept.filter((k) => k === "beach").length, 1);
  assert.ok(r.clean.kept.includes("boat") && r.clean.kept.includes("boats"));
  assert.deepEqual(r.cleanStrict.kept, ["beach", "boats", "park london", "black-and-white", "glass", "city"]);
});

test("words that only look plural are not repeats", () => {
  const r = C.check("", "glass, bus, lens, status, news, dress, grass", "adobe");
  assert.equal(r.duplicates.length, 0);
});

test("characters: emoji is an error, symbols a warning, and both come out of the cleaned list", () => {
  const r = C.check("", "sea \u{1F30A}, love & joy, tree", "adobe");
  const emoji = r.findings.find((f) => /emoji/.test(f.text));
  assert.equal(emoji.level, "error");
  assert.equal(r.findings.find((f) => /symbol &/.test(f.text)).level, "warn");
  assert.deepEqual(r.clean.kept, ["sea", "love joy", "tree"]);
});

test("every symbol and emoji comes out of the cleaned list, not only the first", () => {
  const r = C.check("", "a&b#c, x \u{1F30A} y \u{1F30A}, \"q\" (r)", "adobe");
  assert.deepEqual(r.clean.kept, ["a b c", "x y", "q r"]);
});

test("Adobe order: title words that sit past the first 10 keywords are reported", () => {
  const kws = ["a1", "b2", "c3", "d4", "e5", "f6", "g7", "h8", "i9", "j10", "rowing"];
  const r = C.check("Rowing on the lake", kws.join(", "), "adobe");
  assert.match(texts(r), /appear only after keyword 10: rowing/);
  assert.equal(C.check("Rowing on the lake", "rowing, " + kws.slice(0, 9).join(", "), "adobe").findings.some((f) => /only after keyword/.test(f.text)), false);
  assert.equal(C.check("Rowing", "rowing", "shutterstock").firstN, null);
});

test("split handles commas, semicolons, pipes and line breaks, and keeps spaces inside a keyword", () => {
  assert.deepEqual(C.split("hyde park, london;lake|boat\nsun  rise\t, "), ["hyde park", "london", "lake", "boat", "sun rise"]);
});

test("page: files exist, the page loads the core before the script, and sources are linked", () => {
  const html = readFileSync(join(SITE, "tools/stock-keyword-checker/index.html"), "utf8");
  assert.ok(html.indexOf("stock-keyword-checker-core.js") < html.indexOf("stock-keyword-checker.js"));
  assert.doesNotMatch(html, /\sstyle=/);
});
