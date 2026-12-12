// Wording Review (site/tools/wording-review/): the pure core that counts AI tells, the rule file it reads, and the page.
// The backend port (backend/latextools/prose_tells.py) is held to the same counts by site-tests/test_prose_review_parity.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const read = (p) => readFileSync(join(ROOT, p), "utf8");
const DIR = "site/tools/wording-review/";
const html = read(DIR + "index.html");
const RULES = JSON.parse(read(DIR + "prose-rules.json"));
const P = (() => {
  const mod = { exports: {} };
  new Function("module", "exports", read(DIR + "prose-core.js")).call(mod.exports, mod, mod.exports);
  return mod.exports;
})();
const ids = (t) => P.analyze(t, RULES).hits.map((h) => h.id);

test("rules: every pattern compiles, ids are unique, and levels are tell or note", () => {
  const seen = new Set();
  for (const r of RULES.rules) {
    assert.ok(!seen.has(r.id), r.id); seen.add(r.id);
    assert.ok(["tell", "note"].includes(r.level), r.id);
    for (const k of ["label", "why", "fix", "group"]) assert.ok(r[k] && r[k].length > 3, `${r.id}.${k}`);
    for (const p of r.patterns) {
      assert.doesNotThrow(() => new RegExp(p, "gi"), `${r.id}: ${p}`);
      // The Python port reads the same strings; keep to the shared subset.
      assert.ok(!/\(\?<[=!]?|\(\?P|\\p\{/.test(p), `${r.id} uses syntax Python and JavaScript read differently: ${p}`);
      assert.ok(!new RegExp(p, "gi").test(""), `${r.id} matches the empty string`);
    }
  }
});

test("each tell fires on its own example and the score counts tells per 1,000 words", () => {
  const cases = {
    "not-just-but": "This isn't just a model, it's a platform for everything.",
    "participial-tail": "The rate fell by half, highlighting the importance of training.",
    "copula-avoidance": "The dataset serves as a crucial benchmark.",
    "significance": "Trust plays a pivotal role in adoption.",
    "throat-clearing": "It is important to note that the sample is small.",
    "stacked-hedge": "The effect may potentially reverse.",
    "stock-phrase": "We delve into the data. A growing body of research agrees.",
  };
  for (const [id, text] of Object.entries(cases)) assert.ok(ids(text).includes(id), `${id} missed: ${text}`);
  const a = P.analyze("word ".repeat(998) + "It is important to note that x.", RULES);
  assert.equal(a.tells, 1);
  assert.equal(a.words, 1005);
  assert.equal(a.per1000, 1);
});

test("plain academic prose scores zero", () => {
  const t = "Phishing caused $16 billion in losses in 2024. We collected 7,450 emails from two providers and labeled each " +
    "one. However, past work has not tested whether perturbed emails still reach the inbox. To address this, we sent " +
    "each variant through three filters. The delivery rate rose from 12% to 34%.";
  const a = P.analyze(t, RULES);
  assert.equal(a.tells, 0);
  assert.equal(a.per1000, 0);
});

test("citations, math, quotations, comments and the reference list are never judged", () => {
  const t = [
    "Results agree with prior work \\cite{delve_into_2020} and [12, 14].",
    "As one reader said, \"it is important to note that nobody reads footers.\"",
    "The bound is $x \\cdot \\text{delve into}$. % it is worth noting that",
    "\\begin{equation} \\text{highlighting the importance of} \\end{equation}",
    "\\section*{References}",
    "It is worth noting that this line is in the reference list. We delve into nothing.",
  ].join("\n");
  assert.deepEqual(ids(t), []);
  // Citation keys and their optional notes are not words of the text.
  assert.equal(P.analyze("We agree \\citep[see][p. 5]{smith_2020,jones_2021} here.", RULES).words, 3);
});

test("positions survive blanking, so each hit's text is the author's own words", () => {
  const t = "See \\cite{a,b}. It is worth noting that $x$ grows, underscoring its role.";
  const a = P.analyze(t, RULES);
  assert.equal(P.blank(t).length, t.length);
  for (const h of a.hits) assert.equal(t.slice(h.start, h.end), h.text);
  assert.deepEqual(a.hits.map((h) => h.text), ["It is worth noting that", ", underscoring"]);
});

test("one phrase counts once: overlapping hits keep the tell, not the note", () => {
  const a = P.analyze("This plays a pivotal role in uptake.", RULES);
  assert.equal(a.hits.length, 1);
  assert.equal(a.hits[0].id, "significance");
  assert.equal(a.notes, 0);
});

test("notes are listed but not counted, and escaped dollars do not hide words", () => {
  const a = P.analyze("Moreover, the cost was \\$16 billion and $x$ rose — sharply.", RULES);
  assert.equal(a.tells, 0);
  assert.ok(a.notes >= 2);
  assert.ok(a.words >= 7, String(a.words));
});

test("a percent sign in plain text is a percentage, not a LaTeX comment", () => {
  const plain = "Annotators agreed on 94% of the labels, and it is important to note that the rest were close.";
  assert.equal(P.analyze(plain, RULES).tells, 1);
  assert.equal(P.analyze(plain, RULES).words, 18);
  const tex = "\\section{Data}\nAgreement was 94\\%. % it is important to note that\nDone.";
  assert.equal(P.analyze(tex, RULES).tells, 0);
});

test("bands: short text is not judged; under 1 is low; 3 and over is high", () => {
  assert.equal(P.band(9, 100), "short");
  assert.equal(P.band(0.9, 2000), "low");
  assert.equal(P.band(1, 2000), "some");
  assert.equal(P.band(3, 2000), "high");
});

test("unicode spaces and Windows line ends count the same as plain ones", () => {
  const a = P.analyze("It is worth noting that\r\nthe rate fell.", RULES);
  assert.equal(a.tells, 1);
  assert.equal(a.words, 8);
});

test("page: loads the core, the page script and its stylesheet, with no inline style or script", () => {
  assert.match(html, /<script src="\/tools\/wording-review\/prose-core\.js(\?v=[\w.-]+)?" defer><\/script>/);
  assert.match(html, /<script src="\/tools\/wording-review\/prose-review\.js(\?v=[\w.-]+)?" defer><\/script>/);
  assert.match(html, /<link rel="stylesheet" href="\/tools\/wording-review\/prose-review\.css(\?v=[\w.-]+)?">/);
  assert.doesNotMatch(html, /\sstyle="/);
  assert.doesNotMatch(html, /<script>(?!\s*<\/script>)/);
  assert.match(html, /id="pr-text"/);
  assert.match(html, /id="pr-result" hidden/);
});

test("page copy: no detector names, no bypass promise, and the authorship caveat is there", () => {
  const text = html.replace(/<[^>]+>/g, " ");
  assert.doesNotMatch(text, /turnitin|gptzero|copyleaks|originality\.ai|zerogpt|undetectable|bypass|humaniz/i);
  assert.match(text, /checks wording, not authorship/);
  assert.match(text, /not an? AI detector|Is this an AI detector\?/);
});

test("page copy passes its own check", () => {
  const main = html.slice(html.indexOf('<main id="main-content">'), html.indexOf("</main>"));
  const prose = main.replace(/<p class="pr-sample-text"[\s\S]*?<\/p>/, "")
    .replace(/<section class="tool-howto">\s*<h2>The tells it counts[\s\S]*?<\/section>/, "")
    .replace(/<details>[\s\S]*?<\/details>/g, (d) => d)
    .replace(/&ldquo;[\s\S]*?&rdquo;/g, " ")
    .replace(/<[^>]+>/g, " ").replace(/&[a-z#0-9]+;/g, " ");
  const a = P.analyze(prose, RULES);
  assert.equal(a.tells, 0, JSON.stringify(a.hits));
});
