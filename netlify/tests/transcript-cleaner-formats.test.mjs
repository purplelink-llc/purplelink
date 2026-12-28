// Transcript Cleaner core on exports from common services (2026-12-09 audit): YouTube's automatic captions repeated
// every line, Rev's "Name (00:00:05):" headers and Trint's "[00:00:05] Name: words" lines were not read as speakers.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const mod = { exports: {} };
new Function("module", "exports", readFileSync(join(SITE, "tools/transcript-cleaner/transcript-cleaner-core.js"), "utf8"))(mod, mod.exports);
const T = mod.exports;
const OPT = { output: "text", speakers: true, timestamps: false, paragraphs: true, tags: false };
const clean = (text, name, o) => { const doc = T.parse(text, name); return { doc, txt: T.render(doc, Object.assign({}, OPT, o)).txt.trim() }; };

const YT = `WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.310 align:start position:0%
 
so<00:00:00.160><c> today</c><00:00:00.480><c> we're</c><00:00:00.800><c> going</c>

00:00:02.310 --> 00:00:02.320 align:start position:0%
so today we're going
 

00:00:02.320 --> 00:00:05.110 align:start position:0%
so today we're going
to<00:00:02.560><c> talk</c><00:00:02.720><c> about</c><00:00:03.000><c> phishing</c>

00:00:05.110 --> 00:00:05.120 align:start position:0%
to talk about phishing
 

00:00:05.120 --> 00:00:08.000 align:start position:0%
to talk about phishing
and<00:00:05.400><c> why</c><00:00:05.700><c> it</c><00:00:06.000><c> works</c>
`;

test("YouTube automatic captions: each line once, no stray-line warning", () => {
  const { doc, txt } = clean(YT, "talk.en.vtt");
  assert.equal(txt, "so today we're going to talk about phishing and why it works");
  assert.equal(doc.warnings.length, 1);
  assert.match(doc.warnings[0], /rolling captions.*4 repeated lines were removed/);
});

test("ordinary captions that repeat a line now and then are left alone", () => {
  const vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nYes.\n\n00:00:02.000 --> 00:00:03.000\nYes.\n\n" +
    "00:00:03.000 --> 00:00:04.000\nWe agree on that.\n\n00:00:04.000 --> 00:00:05.000\nThen we start.\n\n00:00:05.000 --> 00:00:06.000\nGood.\n";
  const { doc, txt } = clean(vtt, "a.vtt");
  assert.equal(txt, "Yes. Yes. We agree on that. Then we start. Good.");
  assert.equal(doc.warnings.length, 0);
});

test("Rev: 'Name (00:00:05):' on its own line, or with the words after it", () => {
  const rev = "Jane Doe (00:00:05):\nThanks for joining us today.\n\nBen Ampel (00:00:09):\nHappy to be here.\n\nJane Doe (00:00:12):\nLet us start.\n";
  const a = clean(rev, "rev.txt");
  assert.equal(a.doc.source, "header");
  assert.equal(a.txt, "Jane Doe: Thanks for joining us today.\n\nBen Ampel: Happy to be here.\n\nJane Doe: Let us start.");
  const timed = clean(rev, "rev.txt", { timestamps: true }).txt;
  assert.match(timed, /^\[00:00:05\] Jane Doe: Thanks/);
  const inline = clean("Jane Doe (00:05): Thanks.\nBen Ampel (00:09): Happy to be here.\nJane Doe (00:12): Let us start.\n", "temi.txt");
  assert.equal(inline.txt, "Jane Doe: Thanks.\n\nBen Ampel: Happy to be here.\n\nJane Doe: Let us start.");
});

test("Trint and Sonix: '[00:00:05] Name: words' lines", () => {
  const { doc, txt } = clean("[00:00:05] Jane Doe: Thanks.\n[00:00:09] Ben Ampel: Happy to be here.\n[00:00:12] Jane Doe: Let us start.\n", "t.txt");
  assert.equal(doc.source, "header");
  assert.equal(txt, "Jane Doe: Thanks.\n\nBen Ampel: Happy to be here.\n\nJane Doe: Let us start.");
  const qda = T.render(doc, Object.assign({}, OPT, { output: "nvivo-tsv" })).txt;
  assert.match(qda, /00:00:05\.0/);
});

test("a note with a time in it is not taken for a speaker header", () => {
  const { doc, txt } = clean("Note 10:30: buy milk\nMeeting at 9:00\nWe said yes.\n", "n.txt");
  assert.equal(doc.source, "none");
  assert.equal(txt, "Note 10:30: buy milk Meeting at 9:00 We said yes.");
});
