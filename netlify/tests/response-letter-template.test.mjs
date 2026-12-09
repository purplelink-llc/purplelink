// Response letter template: bullets under a numbered comment are its sub-points, not new comments (2026-12-09 audit:
// they became comments 2 and 3, so the letter had two "Comment 1.2" and two "Comment 1.3").
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../../site/tools/response-letter-template/response-letter.js", import.meta.url), "utf8");
function load() {
  const el = () => ({ value: "", textContent: "", hidden: true, checked: false, addEventListener() {} });
  const els = {};
  const window = {};
  const document = { getElementById: (id) => (els[id] ||= el()) };
  new Function("window", "document", src)(window, document);
  return window.__responseLetter.parse;
}
const parse = load();
const ids = (text) => parse(text).map((s) => s.comments.map((c) => c.id + (c.group ? "/" + c.group : "")));

test("bullets under a numbered comment stay in that comment", () => {
  const s = parse("Reviewer 1\nSummary line.\n1. The sample is small:\n- only 40 participants\n- no power analysis\n2. Theory is thin.\n3. Typos.");
  assert.deepEqual(s[0].comments.map((c) => c.id), ["summary", "1", "2", "3"]);
  assert.match(s[0].comments[1].text, /- only 40 participants\n- no power analysis$/);
});

test("a bulleted minor group after numbered major comments still splits", () => {
  assert.deepEqual(ids("Reviewer 1\nMajor comments:\n1. Sample.\n2. Theory.\nMinor comments:\n- typo p3\n- typo p5"),
    [["1/major", "2/major", "3/minor", "4/minor"]]);
});

test("bullet-only and letter sub-point letters are unchanged", () => {
  assert.deepEqual(ids("Reviewer 2\n- one\n- two\n- three"), [["1", "2", "3"]]);
  assert.deepEqual(ids("Reviewer 1\n1. Main.\n2. See:\n(a) Smith\n(b) Lee\n3. Typos."), [["1", "2", "3"]]);
});
